import type { PrismaClient } from 'generated/prisma/client';
import { z } from 'zod';
import { createTRPCRouter, publicProcedure } from '~/server/api/trpc';
import { getTitleIdent, getTitleOfIdent, LATEST } from '~/utils/uscode';

/**
 * Releases that were imported completely, newest first. This is the same order as in
 * backend/congress_db/releases.py, which picks the release that bills are compared with.
 */
export async function getReleases(db: PrismaClient) {
	const releases = await db.usc_release.findMany({
		select: {
			usc_release_id: true,
			short_title: true,
			release_point: true,
			effective_date: true,
			parser_version: true,
			version_id: true,
		},
		where: { completed_at: { not: null }, version_id: { not: null } },
		orderBy: [
			{ congress: { sort: 'desc', nulls: 'last' } },
			{ law_number: { sort: 'desc', nulls: 'last' } },
			{ effective_date: { sort: 'desc', nulls: 'last' } },
			{ usc_release_id: 'desc' },
		],
	});
	// Two releases can have the same law. The one that excludes others is the older.
	const isOlderTwin = (point: string | null, other: string | null) =>
		!!other && !!point?.startsWith(`${other}not`);
	return releases
		.sort((a, b) =>
			isOlderTwin(a.release_point, b.release_point)
				? 1
				: isOlderTwin(b.release_point, a.release_point)
					? -1
					: 0,
		)
		.map((release) => ({
			...release,
			// Older imports used the name of the file, such as xml_uscAll@118-158
			short_title:
				release.short_title?.replace(/^xml_uscAll@/, 'Public Law ') ??
				null,
			// Releases from before the names were stored only have an id
			slug: release.release_point ?? String(release.usc_release_id),
		}));
}

export async function findRelease(db: PrismaClient, slug: string) {
	const releases = await getReleases(db);
	return slug === LATEST
		? releases[0]
		: releases.find((release) => release.slug === slug);
}

const SECTION_FIELDS = {
	usc_section_id: true,
	usc_ident: true,
	section_display: true,
	heading: true,
	content_type: true,
	occurrence: true,
} as const;

const location = z.object({
	release: z.string().max(100),
	ident: z.string().max(500),
	occurrence: z.number().int().min(1).default(1),
});

/** Bills add sections to the titles of a release, which only have the bill's version */
async function findSection(
	db: PrismaClient,
	versionId: number | null,
	{ ident, occurrence }: { ident: string; occurrence: number },
) {
	return db.usc_section.findFirst({
		select: { ...SECTION_FIELDS, usc_chapter_id: true, parent_id: true },
		where: {
			version_id: versionId,
			// Older imports kept the long dash in numbers such as 80a–22
			usc_ident: {
				in: [ident.replace(/–/g, '-'), ident.replace(/-/g, '–')],
			},
		},
		orderBy: { usc_section_id: 'asc' },
		skip: occurrence - 1,
	});
}

async function getParents(db: PrismaClient, sectionId: number) {
	return db.$queryRaw<
		{
			usc_section_id: number;
			usc_ident: string;
			section_display: string | null;
			heading: string | null;
			occurrence: number | null;
		}[]
	>`
		WITH RECURSIVE parents AS (
			SELECT usc_section_id, parent_id, 0 AS depth
			FROM usc_section WHERE usc_section_id = ${sectionId}
			UNION ALL
			SELECT usc_section.usc_section_id, usc_section.parent_id, depth + 1
			FROM usc_section
			JOIN parents ON usc_section.usc_section_id = parents.parent_id
		)
		SELECT usc_section_id, usc_ident, section_display, heading, occurrence
		FROM parents JOIN usc_section USING (usc_section_id)
		WHERE depth > 0
		ORDER BY depth DESC
	`;
}

export const uscodeRouter = createTRPCRouter({
	releases: publicProcedure.query(({ ctx }) => getReleases(ctx.db)),

	titles: publicProcedure
		.input(z.object({ release: z.string().max(100) }))
		.query(async ({ input, ctx }) => {
			const release = await findRelease(ctx.db, input.release);
			if (!release) return null;
			return ctx.db.usc_chapter.findMany({
				select: {
					usc_chapter_id: true,
					short_title: true,
					long_title: true,
				},
				where: { usc_release_id: release.usc_release_id },
				orderBy: { short_title: 'asc' },
			});
		}),

	/** What is directly in a title, or in a chapter or such of it */
	children: publicProcedure
		.input(
			z.object({
				chapterId: z.number().int(),
				parentId: z.number().int().nullable(),
			}),
		)
		.query(async ({ input, ctx }) => {
			const title = await ctx.db.usc_chapter.findUnique({
				select: { version_id: true },
				where: { usc_chapter_id: input.chapterId },
			});
			if (!title) return [];
			return ctx.db.usc_section.findMany({
				select: SECTION_FIELDS,
				where: {
					usc_chapter_id: input.chapterId,
					parent_id: input.parentId,
					version_id: title.version_id,
				},
				orderBy: { usc_section_id: 'asc' },
			});
		}),

	/** The chapters and such that contain a section, outermost first */
	parents: publicProcedure.input(location).query(async ({ input, ctx }) => {
		const release = await findRelease(ctx.db, input.release);
		if (!release) return [];
		const section = await findSection(ctx.db, release.version_id, input);
		return section ? getParents(ctx.db, section.usc_section_id) : [];
	}),

	/**
	 * A title, chapter or section with its text and notes. Without a title the release
	 * has no such title, and without a section it is the title itself or not there.
	 */
	entry: publicProcedure.input(location).query(async ({ input, ctx }) => {
		const release = await findRelease(ctx.db, input.release);
		if (!release) return null;
		const titles = await ctx.db.usc_chapter.findMany({
			select: {
				usc_chapter_id: true,
				short_title: true,
				long_title: true,
			},
			where: { usc_release_id: release.usc_release_id },
		});
		const titleIdent = getTitleOfIdent(input.ident);
		const title = titles.find(
			(item) => getTitleIdent(item.short_title ?? '') === titleIdent,
		);
		const isTitle = input.ident.toLowerCase() === titleIdent;
		const section = isTitle
			? null
			: await findSection(ctx.db, release.version_id, input);
		if (!title || (!isTitle && !section)) {
			return { found: false as const, title, release };
		}

		const [parents, content, notes] = await Promise.all([
			section ? getParents(ctx.db, section.usc_section_id) : [],
			section
				? ctx.db.usc_content.findMany({
						select: {
							usc_content_id: true,
							parent_id: true,
							usc_ident: true,
							section_display: true,
							heading: true,
							content_str: true,
						},
						where: {
							usc_section_id: section.usc_section_id,
							version_id: release.version_id,
						},
						orderBy: { usc_content_id: 'asc' },
					})
				: [],
			ctx.db.usc_note.findMany({
				select: {
					usc_note_id: true,
					note_type: true,
					heading: true,
					content_str: true,
				},
				where: section
					? { usc_section_id: section.usc_section_id }
					: {
							usc_chapter_id: title.usc_chapter_id,
							usc_section_id: null,
						},
				orderBy: { order_number: 'asc' },
			}),
		]);
		return {
			found: true as const,
			release,
			title,
			section,
			parents,
			content,
			notes,
		};
	}),
});

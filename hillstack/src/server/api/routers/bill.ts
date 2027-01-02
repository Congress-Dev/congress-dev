import { Prisma, type PrismaClient } from 'generated/prisma/client';
import { legislationchamber } from 'generated/prisma/enums';
import { z } from 'zod';
import { buildDiffTree } from '~/server/api/helpers/bill';
import { getChanges } from '~/server/api/helpers/changes';
import { createTRPCRouter, publicProcedure } from '~/server/api/trpc';

/** The version of the bill whose changes are shown */
async function getDiffVersionId(db: PrismaClient, legislation_id: number) {
	const latest = await db.legislation_version.findFirst({
		where: { legislation_id },
		orderBy: { legislation_version_id: 'desc' },
		select: { version_id: true },
	});
	return latest?.version_id ?? null;
}

export const billRouter = createTRPCRouter({
	get: publicProcedure
		.input(
			z.object({
				id: z.number(),
				version: z.optional(z.number()),
			}),
		)
		.query(async ({ input, ctx }) => {
			const { id, version } = input;

			const bill = await ctx.db.legislation.findUniqueOrThrow({
				select: {
					title: true,
					number: true,
					chamber: true,
					legislation_type: true,
					congress: { select: { session_number: true } },
					_count: { select: { legislation_amendment: true } },
					legislation_version: {
						select: {
							legislation_version_id: true,
							legislation_version: true,
							created_at: true,
							effective_date: true,
							legislation_content: {
								select: {
									legislation_content_summary: {
										select: {
											summary: true,
										},
										orderBy: {
											legislation_content_id: 'asc',
										},
									},
								},
								where: {
									content_type: 'legis-body',
								},
							},
							legislation_version_tag: {
								select: {
									tags: true,
								},
							},
						},
						where: {
							...(version && { legislation_version_id: version }),
						},
					},
					legislation_sponsorship: {
						select: {
							cosponsor: true,
							legislator: {
								select: {
									first_name: true,
									last_name: true,
									party: true,
									image_url: true,
									bioguide_id: true,
									job: true,
									state: true,
								},
							},
						},
					},
					legislation_vote: {
						select: {
							id: true,
							question: true,
							independent: true,
							republican: true,
							democrat: true,
							total: true,
							passed: true,
							chamber: true,
							datetime: true,
						},
					},
					legislative_policy_area_association: {
						select: {
							legislative_policy_area: {
								select: {
									name: true,
								},
							},
						},
					},
					legislation_action: {
						select: {
							legislation_action_id: true,
							action_date: true,
							action_type: true,
							action_code: true,
							text: true,
						},
						where: {
							text: { not: null },
							OR: [
								{
									action_type: {
										in: ['President'],
									},
								},
								{
									action_type: {
										in: ['Committee'],
									},
									text: {
										startsWith: 'Referred',
									},
								},
								{
									action_type: {
										in: ['IntroReferral'],
									},
									action_code: 'H11100',
								},
							],
						},
						distinct: ['text'],
					},
				},
				where: { legislation_id: id },
			});

			const signed = bill.legislation_action.find(
				(action) => action.action_code === 'E40000',
			);

			const latestVersion =
				bill.legislation_version[bill.legislation_version.length - 1];

			return {
				...bill,
				signed,
				latestVersion,
			};
		}),
	text: publicProcedure
		.input(
			z.object({
				id: z.number(),
				version: z.optional(z.number()),
			}),
		)
		.query(async ({ input, ctx }) => {
			const { id, version } = input;

			const bill = await ctx.db.legislation.findUniqueOrThrow({
				select: {
					legislation_version: {
						select: {
							legislation_version: true,
							legislation_content: {
								select: {
									heading: true,
									content_str: true,
									content_type: true,
									section_display: true,
									parent_id: true,
									order_number: true,
									legislation_version_id: true,
									legislation_content_id: true,
									legislation_content_summary: {
										select: {
											summary: true,
										},
										orderBy: {
											legislation_content_id: 'asc',
										},
									},
									legislation_action_parse: {
										select: {
											actions: true,
											citations: true,
										},
									},
								},
								orderBy: [
									{ legislation_content_id: 'asc' },
									{ parent_id: 'asc' },
								],
							},
							legislation_version_tag: {
								select: {
									tags: true,
								},
							},
						},
						where: {
							...(version && { legislation_version_id: version }),
						},
					},
				},
				where: { legislation_id: id },
			});

			const latestVersion =
				bill.legislation_version[bill.legislation_version.length - 1];

			return {
				...bill,
				latestVersion,
			};
		}),
	search: publicProcedure
		.input(
			z.object({
				congress: z.optional(z.array(z.number())),
				chamber: z.optional(z.array(z.nativeEnum(legislationchamber))),
				versions: z.optional(z.array(z.string())),
				query: z.optional(z.string()),
				page: z.number(),
				pageSize: z.number(),
			}),
		)
		.query(async ({ input, ctx }) => {
			const { query, congress, chamber, page, pageSize } = input;

			const titleClause = query
				? {
						title: {
							contains: query,
							mode: Prisma.QueryMode.insensitive,
						},
					}
				: {};
			const congressClause = congress
				? { congress: { session_number: { in: congress } } }
				: {};
			const chamberClause = chamber ? { chamber: { in: chamber } } : {};

			const where = {
				...titleClause,
				...congressClause,
				...chamberClause,
			};

			const totalResults = await ctx.db.legislation.count({
				where,
			});

			const legislation = await ctx.db.legislation.findMany({
				select: {
					legislation_id: true,
					chamber: true,
					number: true,
					title: true,
					policy_areas: true,
					legislation_version: {
						select: {
							legislation_version_id: true,
							legislation_version: true,
							effective_date: true,
							version_id: true,
						},
						orderBy: {
							legislation_version_id: 'asc',
						},
					},
					legislation_sponsorship: {
						select: {
							legislator: {
								select: {
									first_name: true,
									last_name: true,
									party: true,
									image_url: true,
								},
							},
						},
						where: { cosponsor: false },
					},
					legislation_type: true,
					legislation_action: {
						select: {
							legislation_action_id: true,
						},
						where: {
							action_code: 'E40000',
						},
					},
					congress: {
						select: {
							session_number: true,
						},
					},
				},
				where,
				orderBy: {
					number: 'asc',
				},
				skip: (page - 1) * pageSize,
				take: pageSize,
			});

			const changes = await getChanges(
				ctx.db,
				legislation.flatMap(
					(bill) => bill.legislation_version.at(-1)?.version_id ?? [],
				),
			);

			return {
				legislation: legislation.map((legislation) => {
					const versionId =
						legislation.legislation_version.at(-1)?.version_id;
					return {
						...legislation,
						signed: legislation.legislation_action[0],
						changes: (versionId && changes.get(versionId)) || null,
					};
				}),
				totalResults,
			};
		}),
	appropriations: publicProcedure
		.input(
			z.object({
				id: z.number(),
			}),
		)
		.query(async ({ input, ctx }) => {
			const legislation = await ctx.db.legislation.findUniqueOrThrow({
				select: {
					legislation_version: {
						select: {
							legislation_version_id: true,
						},
					},
				},
				where: { legislation_id: input.id },
			});

			const latestVersion =
				legislation.legislation_version[
					legislation.legislation_version.length - 1
				];

			const appropriations = await ctx.db.appropriation.findMany({
				select: {
					appropriation_id: true,
					purpose: true,
					amount: true,
					until_expended: true,
					new_spending: true,
					fiscal_years: true,
				},
				where: {
					legislation_version_id:
						latestVersion?.legislation_version_id,
					amount: { not: 0 },
				},
			});

			return appropriations.map((appropriation) => ({
				...appropriation,
				id: appropriation.appropriation_id,
				amount: Number(appropriation.amount),
			}));
		}),
	/** The sections of the US Code that the bill changes, with how many changes each has */
	diffSections: publicProcedure
		.input(z.object({ id: z.number() }))
		.query(async ({ input, ctx }) => {
			const version_id = await getDiffVersionId(ctx.db, input.id);
			if (version_id === null) return [];

			const rows = await ctx.db.usc_content_diff.findMany({
				select: {
					usc_section_id: true,
					usc_chapter: {
						select: { short_title: true, long_title: true },
					},
					usc_section: {
						select: {
							section_display: true,
							heading: true,
							number: true,
						},
					},
				},
				where: { version_id },
			});

			const sections = new Map<
				number,
				(typeof rows)[number] & { changes: number }
			>();
			for (const row of rows) {
				const section = sections.get(row.usc_section_id);
				if (section) section.changes += 1;
				else sections.set(row.usc_section_id, { ...row, changes: 1 });
			}

			const compare = new Intl.Collator('en', { numeric: true }).compare;
			return [...sections.values()].sort(
				(a, b) =>
					compare(
						a.usc_chapter.short_title ?? '',
						b.usc_chapter.short_title ?? '',
					) ||
					compare(
						a.usc_section.number ?? '',
						b.usc_section.number ?? '',
					),
			);
		}),

	/** What the bill changes in one section */
	diffs: publicProcedure
		.input(z.object({ id: z.number(), sectionId: z.number() }))
		.query(async ({ input, ctx }) => {
			const version_id = await getDiffVersionId(ctx.db, input.id);
			const diffs =
				version_id === null
					? []
					: await ctx.db.usc_content_diff.findMany({
							select: {
								usc_content_id: true,
								section_display: true,
								heading: true,
								content_str: true,
							},
							where: {
								version_id,
								usc_section_id: input.sectionId,
							},
						});

			return {
				diffs: Object.fromEntries(
					diffs.map((diff) => [diff.usc_content_id, diff]),
				),
				tree: await buildDiffTree(
					ctx.db,
					diffs.map((diff) => diff.usc_content_id),
				),
			};
		}),
});

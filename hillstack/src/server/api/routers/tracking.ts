import { TRPCError } from '@trpc/server';
import type { PrismaClient } from 'generated/prisma/client';
import { z } from 'zod';
import {
	findBillsByIdents,
	getBillActivity,
} from '~/server/api/helpers/trackedBills';
import { ensureUserIdent } from '~/server/api/helpers/userIdent';
import { createTRPCRouter, privateProcedure } from '~/server/api/trpc';
import { isAtOrBelow, parseCitation } from '~/utils/uscCitation';

async function getTrackedIdents(db: PrismaClient, email: string) {
	const rows = await db.user_interest_usc_content.findMany({
		where: { is_active: true, user_interest: { user_id: email } },
		orderBy: { usc_ident: 'asc' },
		select: { usc_ident: true },
	});
	return [
		...new Set(
			rows.flatMap(
				(x) => x.usc_ident?.trim().replace(/[/%]+$/, '') || [],
			),
		),
	];
}

async function getHeadings(db: PrismaClient, idents: string[]) {
	const query = {
		where: { usc_ident: { in: idents }, heading: { not: null } },
		select: { usc_ident: true, heading: true },
		distinct: ['usc_ident' as const],
		orderBy: { version_id: 'desc' as const },
	};
	const [sections, contents] = await Promise.all([
		db.usc_section.findMany(query),
		db.usc_content.findMany(query),
	]);
	return new Map(
		[...contents, ...sections].map((x) => [x.usc_ident, x.heading?.trim()]),
	);
}

/** The path as the US Code writes it, which has both (a)(1)(A) and (a)(1)(a) */
async function findIdent(db: PrismaClient, ident: string) {
	const select = { usc_ident: true };
	const exact = await db.usc_content.findFirst({
		where: { usc_ident: ident },
		select,
	});
	if (exact) return exact.usc_ident;
	const [section, path] = [
		ident.split('/').slice(0, 5).join('/'),
		ident.split('/').slice(5),
	];
	const found = await db.usc_section.findFirst({
		where: { usc_ident: { equals: section, mode: 'insensitive' } },
		select,
	});
	if (!found?.usc_ident) return null;
	if (path.length === 0) return found.usc_ident;
	const content = await db.usc_content.findFirst({
		where: { usc_ident: [found.usc_ident, ...path].join('/') },
		select,
	});
	return content?.usc_ident ?? null;
}

export const trackingRouter = createTRPCRouter({
	/** The tracked sections and the bills that change them */
	sections: privateProcedure.query(async ({ ctx }) => {
		const idents = await getTrackedIdents(ctx.db, ctx.user.email);
		if (idents.length === 0) return { sections: [], bills: [], total: 0 };

		const [headings, { changes, total }] = await Promise.all([
			getHeadings(ctx.db, idents),
			findBillsByIdents(ctx.db, idents),
		]);
		const activity = await getBillActivity(ctx.db, [...changes.keys()]);

		return {
			sections: idents.map((ident) => ({
				ident,
				heading: headings.get(ident) ?? null,
			})),
			bills: activity.map((bill) => {
				const changed = changes.get(bill.id) ?? [];
				return {
					...bill,
					changes: changed,
					sections: idents.filter((ident) =>
						changed.some((x) => isAtOrBelow(x.ident, ident)),
					),
				};
			}),
			total,
		};
	}),

	/** The bills that the user follows */
	followedBills: privateProcedure.query(async ({ ctx }) => {
		const rows = await ctx.db.user_legislation.findMany({
			where: { user_id: ctx.user.email },
			select: { legislation_id: true },
		});
		return getBillActivity(
			ctx.db,
			rows.flatMap((x) => x.legislation_id ?? []),
		);
	}),

	addSection: privateProcedure
		.input(z.object({ citation: z.string().trim().min(1).max(200) }))
		.mutation(async ({ input, ctx }) => {
			const parsed = parseCitation(input.citation);
			if (!parsed) {
				throw new TRPCError({
					code: 'BAD_REQUEST',
					message:
						'Write it like 42 U.S.C. 1395 or 42 U.S.C. 1395ww(d)',
				});
			}
			const usc_ident = await findIdent(ctx.db, parsed);
			if (!usc_ident) {
				throw new TRPCError({
					code: 'NOT_FOUND',
					message: 'The US Code has no such section',
				});
			}

			const user_id = ctx.user.email;
			await ensureUserIdent(ctx.db, ctx.user);
			const interest =
				(await ctx.db.user_interest.findFirst({
					where: { user_id },
				})) ??
				(await ctx.db.user_interest.create({
					data: { user_id, interest_text: '' },
				}));
			const { user_interest_id } = interest;
			const updated = await ctx.db.user_interest_usc_content.updateMany({
				where: { user_interest_id, usc_ident },
				data: { is_active: true, match_source: 'manual' },
			});
			if (updated.count === 0) {
				await ctx.db.user_interest_usc_content.create({
					data: {
						user_interest_id,
						usc_ident,
						match_source: 'manual',
						is_active: true,
					},
				});
			}
			return usc_ident;
		}),

	removeSection: privateProcedure
		.input(z.object({ ident: z.string() }))
		.mutation(async ({ input, ctx }) => {
			await ctx.db.user_interest_usc_content.updateMany({
				where: {
					user_interest: { user_id: ctx.user.email },
					// Some were stored with a wildcard at the end
					usc_ident: { in: [input.ident, `${input.ident}/%`] },
				},
				data: { is_active: false },
			});
		}),
});

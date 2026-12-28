import { amendmentstatus } from 'generated/prisma/enums';
import { z } from 'zod';
import { createTRPCRouter, publicProcedure } from '~/server/api/trpc';

// The longest amendments are millions of characters, too much for the page. The
// Congressional Record page has the rest.
const TEXT_LIMIT = 20000;

export const amendmentRouter = createTRPCRouter({
	counts: publicProcedure
		.input(z.object({ legislationId: z.number() }))
		.query(async ({ input, ctx }) => {
			const groups = await ctx.db.legislation_amendment.groupBy({
				by: ['status'],
				where: { legislation_id: input.legislationId },
				_count: true,
			});

			return Object.fromEntries(
				groups.map((group) => [group.status, group._count]),
			) as Partial<Record<amendmentstatus, number>>;
		}),
	list: publicProcedure
		.input(
			z.object({
				legislationId: z.number(),
				statuses: z.array(z.nativeEnum(amendmentstatus)),
				page: z.number().int().min(1),
				pageSize: z.number().int().min(1).max(100),
			}),
		)
		.query(async ({ input, ctx }) => {
			const amendments = await ctx.db.legislation_amendment.findMany({
				select: {
					legislation_amendment_id: true,
					chamber: true,
					number: true,
					purpose: true,
					description: true,
					status: true,
					submitted_date: true,
					latest_action_date: true,
					latest_action_text: true,
					parent_amendment: {
						select: { chamber: true, number: true },
					},
					legislation_amendment_sponsorship: {
						select: {
							legislator: {
								select: {
									bioguide_id: true,
									first_name: true,
									last_name: true,
									party: true,
									state: true,
								},
							},
						},
						where: { cosponsor: false },
					},
					legislation_amendment_action: {
						select: { text: true, yeas: true, nays: true },
						where: { yeas: { not: null } },
					},
					_count: {
						select: {
							child_amendments: true,
							legislation_amendment_sponsorship: {
								where: { cosponsor: true },
							},
						},
					},
				},
				where: {
					legislation_id: input.legislationId,
					status: { in: input.statuses },
				},
				orderBy: [
					{ latest_action_date: { sort: 'desc', nulls: 'last' } },
					{ number: 'desc' },
					{ legislation_amendment_id: 'desc' },
				],
				skip: (input.page - 1) * input.pageSize,
				take: input.pageSize,
			});

			// Checked separately, so that the text itself isn't loaded
			const withText = await ctx.db.legislation_amendment.findMany({
				select: { legislation_amendment_id: true },
				where: {
					legislation_amendment_id: {
						in: amendments.map((x) => x.legislation_amendment_id),
					},
					text: { not: null },
				},
			});
			const withTextIds = new Set(
				withText.map((x) => x.legislation_amendment_id),
			);

			return amendments.map(
				({
					legislation_amendment_sponsorship,
					legislation_amendment_action,
					_count,
					...amendment
				}) => ({
					...amendment,
					sponsor: legislation_amendment_sponsorship[0]?.legislator,
					cosponsorCount: _count.legislation_amendment_sponsorship,
					childCount: _count.child_amendments,
					hasText: withTextIds.has(
						amendment.legislation_amendment_id,
					),
					// Votes on motions about the amendment are left out, so only
					// the one that is the latest action counts
					vote: legislation_amendment_action.find(
						(action) =>
							action.text === amendment.latest_action_text,
					),
				}),
			);
		}),
	text: publicProcedure
		.input(z.object({ id: z.number() }))
		.query(async ({ input, ctx }) => {
			const [amendment] = await ctx.db.$queryRaw<
				{
					text: string | null;
					length: number | null;
					crec_granule_id: number | null;
					crec_issue_id: number | null;
				}[]
			>`
				SELECT left(a.text, ${TEXT_LIMIT}::int) AS text,
					length(a.text) AS length,
					g.crec_granule_id,
					g.crec_issue_id
				FROM legislation_amendment a
				LEFT JOIN crec_granule g USING (crec_granule_id)
				WHERE a.legislation_amendment_id = ${input.id}::int`;

			return {
				text: amendment?.text ?? '',
				truncated: (amendment?.length ?? 0) > TEXT_LIMIT,
				recordHref: amendment?.crec_granule_id
					? `/congress/record/${amendment.crec_issue_id}/${amendment.crec_granule_id}`
					: null,
			};
		}),
});

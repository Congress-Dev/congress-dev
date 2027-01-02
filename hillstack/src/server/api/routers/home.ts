import type { Prisma } from 'generated/prisma/client';
import { getChanges } from '~/server/api/helpers/changes';
import { createTRPCRouter, publicProcedure } from '~/server/api/trpc';

/** A count of votes, as stored with a roll call */
function tally(value: Prisma.JsonValue) {
	const data = (
		typeof value === 'string' ? JSON.parse(value) : (value ?? {})
	) as { yay?: number; nay?: number };
	return { yea: data.yay ?? 0, nay: data.nay ?? 0 };
}

export const homeRouter = createTRPCRouter({
	/** The bills that a chamber passed most recently */
	recentBills: publicProcedure.query(async ({ ctx }) => {
		const recent = await ctx.db.legislation_version.findMany({
			select: { legislation_id: true },
			where: {
				legislation_version: {
					in: ['EH', 'ES', 'EAH', 'EAS', 'CPH', 'CPS', 'ENR'],
				},
				effective_date: { not: null, lte: new Date() },
			},
			orderBy: [
				{ effective_date: 'desc' },
				{ legislation_version_id: 'desc' },
			],
			take: 40,
		});
		const ids = [...new Set(recent.map((row) => row.legislation_id))]
			.filter((id) => id !== null)
			.slice(0, 4);

		const bills = await ctx.db.legislation.findMany({
			select: {
				legislation_id: true,
				title: true,
				number: true,
				chamber: true,
				legislation_type: true,
				legislation_sponsorship: {
					select: {
						legislator: {
							select: {
								first_name: true,
								last_name: true,
								party: true,
								state: true,
							},
						},
					},
					where: { cosponsor: false },
				},
				legislation_version: {
					select: {
						version_id: true,
						legislation_version: true,
						effective_date: true,
					},
					orderBy: { legislation_version_id: 'asc' },
				},
				legislation_action: {
					select: {
						action_date: true,
						action_type: true,
						action_code: true,
						text: true,
					},
				},
			},
			where: { legislation_id: { in: ids } },
		});

		const changes = await getChanges(
			ctx.db,
			bills.flatMap(
				(bill) => bill.legislation_version.at(-1)?.version_id ?? [],
			),
		);

		return ids.flatMap((id) => {
			const bill = bills.find((row) => row.legislation_id === id);
			if (!bill) return [];
			const versionId = bill.legislation_version.at(-1)?.version_id;
			return {
				...bill,
				sponsor: bill.legislation_sponsorship[0]?.legislator ?? null,
				changes: (versionId && changes.get(versionId)) || null,
			};
		});
	}),

	/** The latest roll call votes on bills */
	recentVotes: publicProcedure.query(async ({ ctx }) => {
		const votes = await ctx.db.legislation_vote.findMany({
			select: {
				id: true,
				chamber: true,
				datetime: true,
				passed: true,
				republican: true,
				democrat: true,
				independent: true,
				total: true,
				legislation: {
					select: {
						legislation_id: true,
						title: true,
						number: true,
						chamber: true,
						legislation_type: true,
					},
				},
			},
			where: { datetime: { not: null }, legislation_id: { not: null } },
			orderBy: { datetime: 'desc' },
			take: 3,
		});
		return votes.map((vote) => ({
			id: vote.id,
			chamber: vote.chamber,
			datetime: vote.datetime,
			passed: vote.passed,
			legislation: vote.legislation,
			total: tally(vote.total),
			republican: tally(vote.republican),
			democrat: tally(vote.democrat),
			independent: tally(vote.independent),
		}));
	}),
});

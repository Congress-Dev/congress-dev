import { z } from 'zod';
import { adminProcedure, createTRPCRouter } from '~/server/api/trpc';

const pageInput = z.object({
	page: z.number().int().min(0),
	pageSize: z.number().int().min(1).max(100),
});

const legislationSelect = {
	legislation_version: true,
	legislation: {
		select: {
			chamber: true,
			legislation_type: true,
			number: true,
			title: true,
			congress: { select: { session_number: true } },
		},
	},
} as const;

export const adminRouter = createTRPCRouter({
	summary: adminProcedure.query(async ({ ctx }) => {
		const [versions, unfinished, latest, promptTotals] = await Promise.all([
			ctx.db.legislation_version.count(),
			ctx.db.legislation_version.count({
				where: { completed_at: null },
			}),
			ctx.db.legislation_version.aggregate({
				_max: { created_at: true, completed_at: true },
			}),
			ctx.db.prompt_batch.aggregate({
				_count: true,
				_sum: { failed: true },
			}),
		]);

		return {
			versions,
			unfinished,
			lastStarted: latest._max.created_at,
			lastCompleted: latest._max.completed_at,
			promptRuns: promptTotals._count,
			promptFailures: promptTotals._sum.failed ?? 0,
		};
	}),
	billImports: adminProcedure
		.input(pageInput.extend({ unfinishedOnly: z.boolean() }))
		.query(async ({ ctx, input }) => {
			const where = input.unfinishedOnly ? { completed_at: null } : {};
			const [total, rows] = await Promise.all([
				ctx.db.legislation_version.count({ where }),
				ctx.db.legislation_version.findMany({
					where,
					select: {
						...legislationSelect,
						legislation_version_id: true,
						created_at: true,
						completed_at: true,
					},
					orderBy: [
						{ created_at: { sort: 'desc', nulls: 'last' } },
						{ legislation_version_id: 'desc' },
					],
					skip: input.page * input.pageSize,
					take: input.pageSize,
				}),
			]);

			return { total, rows };
		}),
	uscReleases: adminProcedure.query(({ ctx }) =>
		ctx.db.usc_release.findMany({
			select: {
				usc_release_id: true,
				short_title: true,
				effective_date: true,
				created_at: true,
			},
			orderBy: { usc_release_id: 'desc' },
		}),
	),
	promptRuns: adminProcedure
		.input(pageInput)
		.query(async ({ ctx, input }) => {
			const [total, rows] = await Promise.all([
				ctx.db.prompt_batch.count(),
				ctx.db.prompt_batch.findMany({
					select: {
						prompt_batch_id: true,
						created_at: true,
						completed_at: true,
						attempted: true,
						successful: true,
						failed: true,
						skipped: true,
						model: true,
						prompt: { select: { title: true, model: true } },
						legislation_version: { select: legislationSelect },
					},
					orderBy: { prompt_batch_id: 'desc' },
					skip: input.page * input.pageSize,
					take: input.pageSize,
				}),
			]);

			return { total, rows };
		}),
});

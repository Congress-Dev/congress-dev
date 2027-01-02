import { Prisma } from 'generated/prisma/client';
import type { legislatorjob } from 'generated/prisma/enums';
import { z } from 'zod';
import {
	countSponsorship,
	getSeats,
} from '~/server/api/helpers/legislatorStats';
import { createTRPCRouter, publicProcedure } from '~/server/api/trpc';

export const legislatorRouter = createTRPCRouter({
	get: publicProcedure
		.input(
			z.object({
				bioguideId: z.string(),
			}),
		)
		.query(async ({ input, ctx }) => {
			const { bioguideId } = input;

			return ctx.db.legislator.findFirstOrThrow({
				select: {
					first_name: true,
					last_name: true,
					middle_name: true,
					image_url: true,
					image_source: true,
					job: true,
					party: true,
					profile: true,
					state: true,
					twitter: true,
					facebook: true,
					youtube: true,
					instagram: true,
					legislation_sponsorship: {
						select: {
							legislation: {
								select: {
									legislation_id: true,
									title: true,
									number: true,
									chamber: true,
									legislation_type: true,
									congress: {
										select: {
											session_number: true,
										},
									},
								},
							},
						},
						where: {
							cosponsor: false,
						},
						orderBy: {
							legislation: {
								number: 'desc',
							},
						},
						distinct: ['legislation_id'],
						take: 10,
					},
				},
				where: {
					bioguide_id: bioguideId,
				},
			});
		}),
	search: publicProcedure
		.input(
			z.object({
				query: z.optional(z.string()),
				congress: z.optional(z.array(z.number())),
				chamber: z.optional(z.array(z.string())),
				sort: z.enum(['bills', 'name']).default('bills'),
				page: z.number().int().min(1),
				pageSize: z.number().int().min(1).max(100),
			}),
		)
		.query(async ({ input, ctx }) => {
			const { query, congress, chamber, sort, page, pageSize } = input;

			const jobLookup: { [key: string]: legislatorjob } = {
				House: 'Representative',
				Senate: 'Senator',
			};

			const where = {
				...(congress
					? {
							congress_id: { hasSome: congress },
						}
					: {}),
				...(chamber
					? {
							job: {
								in: chamber
									.map((c) => jobLookup[c])
									.filter((c) => c != null),
							},
						}
					: {}),
				...(query
					? {
							OR: [
								{
									first_name: {
										contains: query,
										mode: Prisma.QueryMode.insensitive,
									},
								},
								{
									last_name: {
										search: query,
										mode: Prisma.QueryMode.insensitive,
									},
								},
							],
						}
					: {}),
			};

			const [matches, { session, counts }] = await Promise.all([
				ctx.db.legislator.findMany({
					select: { bioguide_id: true },
					where,
					orderBy: [{ last_name: 'asc' }, { first_name: 'asc' }],
				}),
				countSponsorship(ctx.db),
			]);
			const ids = matches.flatMap((x) => x.bioguide_id ?? []);
			if (sort === 'bills') {
				// The sort is stable, so equals stay in order of name
				ids.sort(
					(a, b) =>
						(counts.get(b)?.sponsored ?? 0) -
						(counts.get(a)?.sponsored ?? 0),
				);
			}
			const pageIds = ids.slice((page - 1) * pageSize, page * pageSize);

			const [members, seats] = await Promise.all([
				ctx.db.legislator.findMany({
					select: {
						first_name: true,
						last_name: true,
						party: true,
						state: true,
						district: true,
						image_url: true,
						bioguide_id: true,
						job: true,
					},
					where: { bioguide_id: { in: pageIds } },
				}),
				getSeats(ctx.db, pageIds),
			]);

			return {
				members: pageIds.flatMap((id) => {
					const member = members.find((x) => x.bioguide_id === id);
					if (!member) return [];
					return {
						...member,
						counts: counts.get(id) ?? null,
						committees: seats.filter((x) => x.bioguide_id === id),
					};
				}),
				/** The Congress the counts are of */
				session,
				totalResults: ids.length,
			};
		}),
});

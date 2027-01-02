import { Prisma, type PrismaClient } from 'generated/prisma/client';

export interface SponsorshipCounts {
	/** Bills they introduced */
	sponsored: number;
	/** Of those, the ones known to have become law */
	law: number;
	cosponsored: number;
}

/** What each legislator has put their name to in the latest Congress that has bills */
export async function countSponsorship(db: PrismaClient) {
	const [latest] = await db.$queryRaw<{ session: number | null }[]>`
		SELECT max(c.session_number) AS session
		FROM congress c
		WHERE EXISTS (
			SELECT 1 FROM legislation l WHERE l.congress_id = c.congress_id
		)`;
	const session = latest?.session ?? null;
	if (session === null) {
		return { session, counts: new Map<string, SponsorshipCounts>() };
	}

	const rows = await db.$queryRaw<(SponsorshipCounts & { id: string })[]>(
		Prisma.sql`
		WITH bills AS (
			SELECT l.legislation_id
			FROM legislation l
			JOIN congress c ON c.congress_id = l.congress_id
			WHERE c.session_number = ${session}
		), laws AS (
			SELECT DISTINCT legislation_id
			FROM legislation_action
			WHERE legislation_id IN (SELECT legislation_id FROM bills)
				AND (action_type = 'BecameLaw'
					OR action_code IN ('36000', 'E30000', 'E40000'))
		)
		SELECT
			s.legislator_bioguide_id AS id,
			count(DISTINCT s.legislation_id)
				FILTER (WHERE s.cosponsor = false)::int AS sponsored,
			count(DISTINCT laws.legislation_id)
				FILTER (WHERE s.cosponsor = false)::int AS law,
			count(DISTINCT s.legislation_id) FILTER (
				WHERE s.cosponsor AND s.sponsorship_withdrawn_date IS NULL
			)::int AS cosponsored
		FROM legislation_sponsorship s
		JOIN bills USING (legislation_id)
		LEFT JOIN laws USING (legislation_id)
		WHERE s.legislator_bioguide_id IS NOT NULL
		GROUP BY 1`,
	);
	return {
		session,
		counts: new Map(rows.map(({ id, ...counts }) => [id, counts])),
	};
}

/** The committees that the legislators are on now, those they lead first */
export async function getSeats(db: PrismaClient, ids: string[]) {
	try {
		const seats = await db.legislator_committee.findMany({
			where: { bioguide_id: { in: ids } },
			select: {
				bioguide_id: true,
				title: true,
				legislation_committee: {
					select: { legislation_committee_id: true, name: true },
				},
			},
		});
		return seats
			.map(({ legislation_committee, ...seat }) => ({
				...seat,
				id: legislation_committee.legislation_committee_id,
				name: legislation_committee.name,
			}))
			.sort(
				(a, b) =>
					Number(!a.title) - Number(!b.title) ||
					a.name.localeCompare(b.name),
			);
	} catch (error) {
		// Deploying doesn't migrate the database, so the table may not be there yet
		if (
			error instanceof Prisma.PrismaClientKnownRequestError &&
			error.code === 'P2021'
		) {
			return [];
		}
		throw error;
	}
}

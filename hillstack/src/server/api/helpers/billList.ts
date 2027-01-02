import { Prisma, type PrismaClient } from 'generated/prisma/client';
import type { legislationchamber } from 'generated/prisma/enums';

export interface BillListFilter {
	query?: string;
	congress?: number[];
	chamber?: legislationchamber[];
}

export interface BillStatusRow {
	legislation_id: number;
	/** Index in BILL_STAGES */
	stage: number;
	passed_house: boolean;
	passed_senate: boolean;
	vetoed: boolean;
	last_moved: Date | null;
}

/**
 * How far each bill has got and when it last moved, as one table to select from. The
 * rules are those of getMilestones in utils/billStatus, which has to be changed with it.
 */
function statusTable({ query, congress, chamber }: BillListFilter) {
	const conditions = [Prisma.sql`true`];
	if (query) {
		const pattern = `%${query.replace(/[\\%_]/g, '\\$&')}%`;
		conditions.push(Prisma.sql`l.title ILIKE ${pattern}`);
	}
	if (congress?.length) {
		conditions.push(
			Prisma.sql`c.session_number IN (${Prisma.join(congress)})`,
		);
	}
	if (chamber?.length) {
		conditions.push(
			Prisma.sql`l.chamber::text IN (${Prisma.join(chamber)})`,
		);
	}

	return Prisma.sql`
		WITH bills AS (
			SELECT l.legislation_id
			FROM legislation l
			LEFT JOIN congress c ON c.congress_id = l.congress_id
			WHERE ${Prisma.join(conditions, ' AND ')}
		), actions AS (
			SELECT
				legislation_id,
				bool_or(action_type = 'BecameLaw'
					OR action_code IN ('36000', 'E30000', 'E40000')) AS law,
				bool_or(action_code IN ('28000', 'E20000')) AS presented,
				bool_or(text ILIKE 'vetoed by%') AS vetoed,
				bool_or(action_code IN ('5000', '14000')
					OR text ILIKE '%referred to %') AS committee,
				bool_or(action_code = '8000') AS house,
				bool_or(action_code = '17000') AS senate,
				max(action_date) FILTER (WHERE action_date <= current_date)
					AS last_moved
			FROM legislation_action
			WHERE legislation_id IN (SELECT legislation_id FROM bills)
			GROUP BY legislation_id
		), versions AS (
			SELECT
				legislation_id,
				bool_or(legislation_version::text IN
					('EH', 'EAH', 'CPH', 'RFS', 'RDS', 'ENR')) AS house,
				bool_or(legislation_version::text IN
					('ES', 'EAS', 'CPS', 'RFH', 'RHS', 'ENR')) AS senate,
				-- The date of an enrolled text isn't when something happened
				max(effective_date) FILTER (WHERE effective_date <= current_date
					AND legislation_version::text IS DISTINCT FROM 'ENR')
					AS last_moved
			FROM legislation_version
			WHERE legislation_id IN (SELECT legislation_id FROM bills)
			GROUP BY legislation_id
		), combined AS (
			SELECT
				b.legislation_id,
				coalesce(a.law, false) AS law,
				coalesce(a.presented, false) AS presented,
				coalesce(a.vetoed, false) AS vetoed,
				coalesce(a.committee, false) AS committee,
				coalesce(a.house, false) OR coalesce(v.house, false)
					AS passed_house,
				coalesce(a.senate, false) OR coalesce(v.senate, false)
					AS passed_senate,
				greatest(a.last_moved, v.last_moved) AS last_moved
			FROM bills b
			LEFT JOIN actions a USING (legislation_id)
			LEFT JOIN versions v USING (legislation_id)
		), status AS (
			SELECT
				legislation_id,
				passed_house,
				passed_senate,
				vetoed,
				last_moved,
				CASE
					WHEN law THEN 4
					WHEN presented OR vetoed
						OR (passed_house AND passed_senate) THEN 3
					WHEN passed_house OR passed_senate THEN 2
					WHEN committee THEN 1
					ELSE 0
				END AS stage
			FROM combined
		)`;
}

/** How many of the filtered bills are at each stage */
export async function countStages(
	db: PrismaClient,
	filter: BillListFilter,
): Promise<number[]> {
	const rows = await db.$queryRaw<{ stage: number; count: number }[]>`
		${statusTable(filter)}
		SELECT stage, count(*)::int AS count FROM status GROUP BY stage`;
	return [0, 1, 2, 3, 4].map(
		(stage) => rows.find((row) => row.stage === stage)?.count ?? 0,
	);
}

/** One page of the filtered bills, in order */
export function listBills(
	db: PrismaClient,
	filter: BillListFilter,
	{
		stage,
		sort,
		page,
		pageSize,
	}: {
		stage?: number;
		sort: 'activity' | 'number';
		page: number;
		pageSize: number;
	},
): Promise<BillStatusRow[]> {
	const where =
		stage === undefined
			? Prisma.empty
			: Prisma.sql`WHERE s.stage = ${stage}`;
	const order =
		sort === 'activity'
			? Prisma.sql`s.last_moved DESC NULLS LAST, s.legislation_id DESC`
			: Prisma.sql`l.number, s.legislation_id`;
	return db.$queryRaw<BillStatusRow[]>`
		${statusTable(filter)}
		SELECT s.*
		FROM status s
		JOIN legislation l USING (legislation_id)
		${where}
		ORDER BY ${order}
		LIMIT ${pageSize} OFFSET ${(page - 1) * pageSize}`;
}

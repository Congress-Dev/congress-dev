import { Prisma, type PrismaClient } from 'generated/prisma/client';
import { getIdentPatterns } from '~/server/api/helpers/uscIdent';
import {
	formatBillNumber,
	getDebatedPages,
	getDebates,
	getLastStage,
	getMilestones,
	type RecordEntry,
	toDay,
} from '~/utils/billStatus';
import {
	type ChangeKind,
	type SectionChange,
	summarizeChanges,
} from '~/utils/uscCitation';

export const MAX_BILLS = 100;

const asDay = (date: Date | null | undefined) => (date ? toDay(date) : null);

interface ChangeRow {
	legislation_id: number;
	usc_ident: string;
	kind: ChangeKind;
	total: number;
}

/**
 * The bills that change something at or below the paths, with what their latest version
 * changes there. Only the ones with the latest actions, when there are many.
 */
export async function findBillsByIdents(db: PrismaClient, idents: string[]) {
	const changes = new Map<number, SectionChange[]>();
	const patterns = getIdentPatterns(idents);
	if (patterns.length === 0) return { changes, total: 0 };

	// The content is found by its section, because the table of sections is much smaller.
	// The section can be the path, inside of it, or around it.
	const around = idents.flatMap((ident) => {
		const parts = ident.split('/');
		return parts
			.slice(4)
			.flatMap(
				(_, i) =>
					getIdentPatterns([parts.slice(0, i + 5).join('/')])[0],
			);
	});

	const rows = await db.$queryRaw<ChangeRow[]>(Prisma.sql`
		WITH changed AS (
			SELECT
				lv.legislation_id,
				lv.legislation_version_id,
				lv.effective_date,
				uc.usc_ident,
				CASE
					WHEN BOOL_OR(uc.version_id = lv.version_id) THEN 'added'
					WHEN BOOL_AND(
						ucd.content_str = '' AND ucd.heading = ''
						AND ucd.section_display = ''
					) THEN 'struck'
					ELSE 'changed'
				END AS kind
			FROM usc_section us
			JOIN usc_content_diff ucd ON ucd.usc_section_id = us.usc_section_id
			JOIN usc_content uc ON uc.usc_content_id = ucd.usc_content_id
			JOIN legislation_version lv ON lv.version_id = ucd.version_id
			WHERE us.usc_ident ILIKE ANY(${[...patterns, ...around]}::text[])
				AND uc.usc_ident ILIKE ANY(${patterns}::text[])
				AND lv.legislation_id IS NOT NULL
			GROUP BY 1, 2, 3, 4
		),
		latest AS (
			SELECT DISTINCT ON (legislation_id) legislation_id, legislation_version_id
			FROM changed
			ORDER BY legislation_id, effective_date DESC NULLS LAST,
				legislation_version_id DESC
		),
		recent AS (
			SELECT latest.legislation_id
			FROM latest
			LEFT JOIN legislation_action la USING (legislation_id)
			GROUP BY latest.legislation_id
			ORDER BY MAX(la.action_date) DESC NULLS LAST, latest.legislation_id DESC
			LIMIT ${MAX_BILLS}
		)
		SELECT
			changed.legislation_id,
			changed.usc_ident,
			changed.kind,
			(SELECT COUNT(*) FROM latest)::int AS total
		FROM changed
		JOIN latest USING (legislation_id, legislation_version_id)
		JOIN recent USING (legislation_id)
	`);

	for (const { legislation_id, usc_ident, kind } of rows) {
		const list = changes.get(legislation_id) ?? [];
		list.push({ ident: usc_ident, kind });
		changes.set(legislation_id, list);
	}
	for (const [id, list] of changes) changes.set(id, summarizeChanges(list));
	return { changes, total: rows[0]?.total ?? 0 };
}

interface Entry extends RecordEntry {
	issueId: number;
	granuleId: number;
	section: string | null;
	title: string | null;
}

interface CitingRow {
	legislation_id: number;
	crec_granule_id: number;
	crec_issue_id: number;
	issue_date: Date | null;
	section: string | null;
	title: string | null;
	page_start: string | null;
	page_end: string | null;
}

/** The status, votes and Congressional Record entries of bills, latest activity first */
export async function getBillActivity(db: PrismaClient, ids: number[]) {
	if (ids.length === 0) return [];

	const [bills, citing] = await Promise.all([
		db.legislation.findMany({
			where: { legislation_id: { in: ids } },
			select: {
				legislation_id: true,
				title: true,
				number: true,
				chamber: true,
				legislation_type: true,
				congress: { select: { session_number: true } },
				legislation_action: {
					select: {
						action_date: true,
						action_type: true,
						action_code: true,
						text: true,
					},
				},
				legislation_version: {
					select: { legislation_version: true, effective_date: true },
				},
				legislation_vote: {
					select: {
						id: true,
						chamber: true,
						question: true,
						passed: true,
						total: true,
						datetime: true,
					},
				},
			},
		}),
		// The Daily Digest lists every bill, so it isn't a mention
		db.$queryRaw<CitingRow[]>(Prisma.sql`
			SELECT DISTINCT
				ref.legislation_id, g.crec_granule_id, g.crec_issue_id, i.issue_date,
				g.section::text AS section, g.title, g.page_start, g.page_end
			FROM crec_bill_reference ref
			JOIN crec_speech s ON s.crec_speech_id = ref.crec_speech_id
			JOIN crec_granule g ON g.crec_granule_id = s.crec_granule_id
			JOIN crec_issue i ON i.crec_issue_id = g.crec_issue_id
			WHERE ref.legislation_id = ANY(${ids}::int[])
				AND g.section IS DISTINCT FROM 'DailyDigest'
		`),
	]);

	const pagesById = new Map(
		bills.map((bill) => [
			bill.legislation_id,
			getDebatedPages(bill.legislation_action),
		]),
	);
	const days = new Set([...pagesById.values()].flat().map((x) => x.date));
	const debated = days.size
		? await db.crec_granule.findMany({
				where: {
					section: { in: ['House', 'Senate'] },
					crec_issue: {
						issue_date: {
							in: [...days].map((day) => new Date(day)),
						},
					},
				},
				select: {
					crec_granule_id: true,
					crec_issue_id: true,
					section: true,
					title: true,
					page_start: true,
					page_end: true,
					crec_issue: { select: { issue_date: true } },
				},
			})
		: [];

	const citingById = new Map<number, Entry[]>();
	for (const row of citing) {
		const list = citingById.get(row.legislation_id) ?? [];
		list.push({
			issueId: row.crec_issue_id,
			granuleId: row.crec_granule_id,
			section: row.section,
			title: row.title,
			date: asDay(row.issue_date),
			page_start: row.page_start,
			page_end: row.page_end,
			cites: true,
		});
		citingById.set(row.legislation_id, list);
	}

	const result = bills.map((bill) => {
		const id = bill.legislation_id;
		const entries = citingById.get(id) ?? [];
		const known = new Set(entries.map((x) => x.granuleId));
		const others: Entry[] = debated
			.filter((x) => !known.has(x.crec_granule_id))
			.map((x) => ({
				issueId: x.crec_issue_id ?? 0,
				granuleId: x.crec_granule_id,
				section: x.section,
				title: x.title,
				date: asDay(x.crec_issue?.issue_date),
				page_start: x.page_start,
				page_end: x.page_end,
				cites: false,
			}));
		const debates = getDebates(
			[...entries, ...others],
			pagesById.get(id) ?? [],
		);
		const record = [...new Set([...debates, ...entries])]
			.map((entry) => ({
				issueId: entry.issueId,
				granuleId: entry.granuleId,
				section: entry.section,
				title: entry.title,
				date: entry.date,
				pages:
					entry.page_end && entry.page_end !== entry.page_start
						? `${entry.page_start}-${entry.page_end}`
						: entry.page_start,
				debated: debates.has(entry),
			}))
			.sort((a, b) => (b.date ?? '').localeCompare(a.date ?? ''));

		const milestones = getMilestones(
			bill.legislation_action,
			bill.legislation_version,
		).map((x) => ({ ...x, date: asDay(x.date) }));
		const votes = bill.legislation_vote.map((vote) => {
			const total = (
				typeof vote.total === 'string'
					? JSON.parse(vote.total)
					: vote.total
			) as { yay?: number; nay?: number } | null;
			return {
				id: vote.id,
				chamber: vote.chamber,
				question: vote.question,
				passed: vote.passed,
				yay: total?.yay ?? null,
				nay: total?.nay ?? null,
				date: asDay(vote.datetime),
			};
		});

		const status = milestones.reduce((best, x) =>
			x.stage >= best.stage ? x : best,
		);
		const latestDate =
			[
				...bill.legislation_action.map((x) => asDay(x.action_date)),
				...votes.map((x) => x.date),
				...milestones.map((x) => x.date),
			]
				.filter((x) => x !== null)
				.sort()
				.at(-1) ?? null;

		return {
			id,
			title: bill.title ?? 'Untitled',
			number: formatBillNumber(bill),
			congress: bill.congress?.session_number ?? null,
			stage: status.stage,
			finished: status.stage >= getLastStage(bill.legislation_type),
			status,
			latestDate,
			milestones,
			votes,
			record,
		};
	});
	return result.sort((a, b) =>
		(b.latestDate ?? '').localeCompare(a.latestDate ?? ''),
	);
}

export type BillActivity = Awaited<ReturnType<typeof getBillActivity>>[number];

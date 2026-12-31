/**
 * How far a bill has got, worked out from its actions and versions. The codes are those of
 * https://github.com/usgpo/bill-status/blob/main/BILLSTATUS-XML_User_User-Guide.md
 */
export const BILL_STAGES = [
	'Introduced',
	'In committee',
	'Passed one chamber',
	'Passed both chambers',
	'Law',
] as const;

export const LAW_STAGE = 4;

/** Resolutions of one chamber or both are done when passed. They don't become law. */
export function getLastStage(legislationType: string | null): number {
	if (legislationType === 'Res') return 2;
	return legislationType === 'CRes' ? 3 : LAW_STAGE;
}

type Chamber = 'House' | 'Senate';

export interface StatusAction {
	action_date: Date | null;
	action_type: string | null;
	action_code: string | null;
	text: string | null;
}

export interface StatusVersion {
	legislation_version: string | null;
	effective_date: Date | null;
}

export interface Milestone {
	stage: number;
	label: string;
	date: Date | null;
	/** Of the chamber that passed it */
	chamber?: Chamber;
}

const PASSED_CODES: Record<string, Chamber> = {
	'8000': 'House',
	'17000': 'Senate',
};

/** Versions that only exist once a chamber has passed the bill */
const PASSED_VERSIONS: Record<string, Chamber[]> = {
	EH: ['House'],
	EAH: ['House'],
	CPH: ['House'],
	RFS: ['House'],
	RDS: ['House'],
	ES: ['Senate'],
	EAS: ['Senate'],
	CPS: ['Senate'],
	RFH: ['Senate'],
	RHS: ['Senate'],
	ENR: ['House', 'Senate'],
};

/** Such as "Read twice and referred to the Committee on Finance." */
const REFERRED = /\breferred to (.+?)(?:\.?$|\. |, and in addition| \()/i;

const PRESENTED_CODES = ['28000', 'E20000'];
const REPORTED_CODES = ['5000', '14000'];
const LAW_CODES = ['36000', 'E30000', 'E40000'];

const time = (date: Date | null) => date?.getTime() ?? Number.POSITIVE_INFINITY;

function earliest<T>(items: T[], getDate: (item: T) => Date | null) {
	return items.reduce<T | undefined>(
		(best, item) =>
			best === undefined || time(getDate(item)) < time(getDate(best))
				? item
				: best,
		undefined,
	);
}

/** What the bill has been through, in the order of the stages */
export function getMilestones(
	actions: StatusAction[],
	versions: StatusVersion[],
): Milestone[] {
	const firstAction = earliest(actions, (x) => x.action_date);
	const firstVersion = earliest(versions, (x) => x.effective_date);
	const milestones: Milestone[] = [
		{
			stage: 0,
			label: 'Introduced',
			date:
				firstAction?.action_date ??
				firstVersion?.effective_date ??
				null,
		},
	];

	const referral = earliest(
		actions.filter((x) => REFERRED.test(x.text ?? '')),
		(x) => x.action_date,
	);
	if (referral) {
		milestones.push({
			stage: 1,
			label: `Referred to ${REFERRED.exec(referral.text ?? '')?.[1]}`,
			date: referral.action_date,
		});
	}
	const reported = earliest(
		actions.filter((x) => REPORTED_CODES.includes(x.action_code ?? '')),
		(x) => x.action_date,
	);
	if (reported) {
		milestones.push({
			stage: 1,
			label: 'Reported by committee',
			date: reported.action_date,
		});
	}

	const passed: Milestone[] = [];
	for (const chamber of ['House', 'Senate'] as const) {
		const action = earliest(
			actions.filter(
				(x) => PASSED_CODES[x.action_code ?? ''] === chamber,
			),
			(x) => x.action_date,
		);
		const version = earliest(
			versions.filter((x) =>
				PASSED_VERSIONS[x.legislation_version ?? '']?.includes(chamber),
			),
			(x) => x.effective_date,
		);
		if (action || version) {
			passed.push({
				stage: 2,
				label: `Passed ${chamber}`,
				date: action?.action_date ?? version?.effective_date ?? null,
				chamber,
			});
		}
	}
	passed.sort((a, b) => time(a.date) - time(b.date));
	if (passed[1]) passed[1].stage = 3;
	milestones.push(...passed);

	const presented = earliest(
		actions.filter((x) => PRESENTED_CODES.includes(x.action_code ?? '')),
		(x) => x.action_date,
	);
	if (presented) {
		milestones.push({
			stage: 3,
			label: 'Presented to the President',
			date: presented.action_date,
		});
	}
	const vetoed = earliest(
		actions.filter((x) => /^vetoed by/i.test(x.text ?? '')),
		(x) => x.action_date,
	);
	if (vetoed) {
		milestones.push({
			stage: 3,
			label: 'Vetoed by the President',
			date: vetoed.action_date,
		});
	}

	const law = earliest(
		actions.filter(
			(x) =>
				x.action_type === 'BecameLaw' ||
				LAW_CODES.includes(x.action_code ?? ''),
		),
		(x) => x.action_date,
	);
	if (law) {
		milestones.push({
			stage: LAW_STAGE,
			label: 'Became law',
			date: law.action_date,
		});
	}
	return milestones;
}

const PAGE_LISTS =
	/consideration: CR (?:(\d{1,2})\/(\d{1,2})\/(\d{4}) )?([HSE]\d+(?:-[HSE]?\d+)?(?:, ?[HSE]\d+(?:-[HSE]?\d+)?)*)/g;

export interface RecordPages {
	/** YYYY-MM-DD */
	date: string;
	/** H or S */
	prefix: string;
	start: number;
	end: number;
}

export const toDay = (date: Date) => date.toISOString().slice(0, 10);

/**
 * The pages of the Congressional Record where a chamber considered the bill, from actions
 * such as "Passed House. (consideration: CR H4120-4127)". Other pages that actions name
 * only have its text.
 */
export function getDebatedPages(actions: StatusAction[]): RecordPages[] {
	const result: RecordPages[] = [];
	for (const { text, action_date } of actions) {
		for (const match of (text ?? '').matchAll(PAGE_LISTS)) {
			const [, month, day, year, list = ''] = match;
			const date = year
				? `${year}-${month?.padStart(2, '0')}-${day?.padStart(2, '0')}`
				: action_date && toDay(action_date);
			if (!date) continue;
			for (const range of list.split(/, ?/)) {
				const [first = '', last = first] = range.split('-');
				const start = first.slice(1);
				const end = last.replace(/^\D/, '');
				result.push({
					date,
					prefix: first.charAt(0),
					start: Number(start),
					// S6904-11 is up to S6911
					end: Number(
						end.length < start.length
							? start.slice(0, -end.length) + end
							: end,
					),
				});
			}
		}
	}
	return result;
}

export interface RecordEntry {
	date: string | null;
	page_start: string | null;
	page_end: string | null;
	/** Whether a speech in it cites the bill */
	cites: boolean;
}

/** Whether the entry has some of the pages. Entries often share their first or last page. */
function overlap(entry: RecordEntry, pages: RecordPages): number {
	const start = entry.page_start;
	if (!start || entry.date !== pages.date) return 0;
	if (start.charAt(0) !== pages.prefix) return 0;
	const first = Number(start.slice(1));
	const last = Number((entry.page_end ?? start).slice(1));
	return Math.max(
		0,
		Math.min(last, pages.end) - Math.max(first, pages.start) + 1,
	);
}

/** The entries with the debates: the ones that cite the bill, or else the longest one */
export function getDebates<T extends RecordEntry>(
	entries: T[],
	pages: RecordPages[],
): Set<T> {
	const result = new Set<T>();
	for (const range of pages) {
		const found = entries.filter((entry) => overlap(entry, range) > 0);
		const citing = found.filter((entry) => entry.cites);
		const longest = found.reduce<T | undefined>(
			(best, entry) =>
				best && overlap(best, range) >= overlap(entry, range)
					? best
					: entry,
			undefined,
		);
		for (const entry of citing.length ? citing : [longest]) {
			if (entry) result.add(entry);
		}
	}
	return result;
}

const BILL_TYPES: Record<string, [house: string, senate: string]> = {
	Bill: ['H.R.', 'S.'],
	Res: ['H.Res.', 'S.Res.'],
	JRes: ['H.J.Res.', 'S.J.Res.'],
	CRes: ['H.Con.Res.', 'S.Con.Res.'],
};

export function formatBillNumber(bill: {
	legislation_type: string | null;
	chamber: string | null;
	number: number | null;
}): string {
	const names = BILL_TYPES[bill.legislation_type ?? 'Bill'];
	return `${names?.[bill.chamber === 'Senate' ? 1 : 0] ?? ''} ${bill.number ?? ''}`.trim();
}

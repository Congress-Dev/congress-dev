/**
 * Paths of the US Code viewer: /congress/uscode/<release>/<identifier>, such as
 * /congress/uscode/119-154/t42/s1395 or /congress/uscode/latest/t28a/courtRules/App/rule1.
 *
 * Identifiers are used instead of section numbers, because the appendices have several
 * sections with the same number. The few identifiers that a title has twice get ~2.
 */
const IDENT_PREFIX = '/us/usc/';
const BASE_PATH = '/congress/uscode';

export const LATEST = 'latest';

export interface USCodeLocation {
	release: string;
	/** Such as /us/usc/t42/s1395, or null for the list of titles */
	ident: string | null;
	occurrence: number;
}

function getIdentPath(ident?: string | null, occurrence = 1): string {
	const path = ident?.startsWith(IDENT_PREFIX)
		? ident
				.slice(IDENT_PREFIX.length)
				.split('/')
				.map((part) => `/${encodeURIComponent(part)}`)
				.join('')
		: '';
	return path && occurrence > 1 ? `${path}~${occurrence}` : path;
}

export function getUSCodePath(
	release: string,
	ident?: string | null,
	occurrence = 1,
): string {
	return `${BASE_PATH}/${release}${getIdentPath(ident, occurrence)}`;
}

/** Without releases, the page compares the two newest ones */
export function getUSCodeComparePath(
	releases: { from?: string; to?: string },
	ident?: string | null,
	occurrence = 1,
): string {
	const query = new URLSearchParams();
	if (releases.from) query.set('from', releases.from);
	if (releases.to) query.set('to', releases.to);
	const path = `${BASE_PATH}/compare${getIdentPath(ident, occurrence)}`;
	return query.size ? `${path}?${query}` : path;
}

/** Reads the path parameter of the viewer, which Next.js leaves encoded */
export function parseUSCodePath(path: string[] = []): USCodeLocation {
	const [release = LATEST, ...parts] = path;
	return { release: decodePart(release), ...parseIdentPath(parts) };
}

function decodePart(part: string): string {
	try {
		return decodeURIComponent(part);
	} catch {
		return part;
	}
}

export function parseIdentPath(
	parts: string[] = [],
): Omit<USCodeLocation, 'release'> {
	const [, ident = '', occurrence] =
		/^(.*?)(?:~(\d{1,4}))?$/.exec(parts.map(decodePart).join('/')) ?? [];
	return {
		ident: ident ? `${IDENT_PREFIX}${ident}` : null,
		occurrence: Math.max(1, Number(occurrence ?? 1)),
	};
}

/** "05A" is /us/usc/t5a */
export function getTitleIdent(shortTitle: string): string {
	return `${IDENT_PREFIX}t${shortTitle.replace(/^0+/, '').toLowerCase()}`;
}

/** The title that an identifier belongs to, such as /us/usc/t5a */
export function getTitleOfIdent(ident: string): string {
	return ident.split('/').slice(0, 4).join('/').toLowerCase();
}

const CITE_TAGS = /<\/?usccite\b[^>]*>/g;
const SECTION_SIGNS = /\b(?:SS){1,2}(?=\s\d)/g;

const toSectionSigns = (match: string) => '§'.repeat(match.length / 2);

/** Headings are stored in ASCII, where § became SS. Also removes the citation tags. */
export function formatUSCodeText(text: string | null | undefined): string {
	return (text ?? '')
		.replace(CITE_TAGS, '')
		.replace(SECTION_SIGNS, toSectionSigns)
		.trim();
}

export interface USCodeSegment {
	text: string;
	/** The identifier that the text refers to, if it is a reference */
	ident?: string;
}

/**
 * formatUSCodeText, split where the references are. The links are [start, end, ident]
 * as stored, with positions that don't count the citation tags.
 */
export function splitUSCodeText(
	text: string | null | undefined,
	links: unknown,
): USCodeSegment[] {
	const plain = (text ?? '').replace(CITE_TAGS, '');
	const formatted = plain.replace(SECTION_SIGNS, toSectionSigns);
	// Positions move back by what the section signs before them saved, and the trim
	const signs = [...plain.matchAll(SECTION_SIGNS)];
	const trimmed = formatted.length - formatted.trimStart().length;
	const move = (position: number) =>
		signs.reduce(
			(moved, sign) =>
				sign.index < position ? moved - sign[0].length / 2 : moved,
			position,
		) - trimmed;

	const result = formatted.trim();
	const segments: USCodeSegment[] = [];
	let done = 0;
	for (const link of Array.isArray(links) ? links : []) {
		const [start, end, ident] = link as [number, number, string];
		const [from, to] = [move(start), move(end)];
		if (from < done || to <= from || to > result.length) continue;
		segments.push({ text: result.slice(done, from) });
		segments.push({ text: result.slice(from, to), ident });
		done = to;
	}
	segments.push({ text: result.slice(done) });
	return segments.filter((segment) => segment.text);
}

/**
 * Where a reference leads within a release. There are pages for sections and what
 * contains them, so a reference to part of a section leads to its place on the page.
 */
export function getUSCodeCitationPath(release: string, ident: string): string {
	const parts = ident.split('/');
	const isWithinSection = parts.length > 5 && /^s\d/.test(parts[4] ?? '');
	if (!isWithinSection) return getUSCodePath(release, ident);
	const section = parts.slice(0, 5).join('/');
	return `${getUSCodePath(release, section)}#${ident}`;
}

export function formatUSCodeHeading(item: {
	section_display: string | null;
	heading: string | null;
}): string {
	const display = formatUSCodeText(item.section_display);
	const heading = formatUSCodeText(item.heading);
	// "CHAPTER 7-" and "Social Security" are printed as one line in the US Code
	return `${display}${display.endsWith('-') ? '' : ' '}${heading}`.trim();
}

/** Release dates have no time, so they must not move to another day by time zone */
export function formatReleaseDate(date: Date | null): string {
	return date
		? date.toLocaleDateString('en-US', {
				dateStyle: 'medium',
				timeZone: 'UTC',
			})
		: '';
}

/** The names of titles are stored in capitals */
export function titleCase(name: string): string {
	return name
		.toLowerCase()
		.replace(/(?!^)\b(and|of|the)\b|\b\w/g, (word, small) =>
			small ? word : word.toUpperCase(),
		);
}

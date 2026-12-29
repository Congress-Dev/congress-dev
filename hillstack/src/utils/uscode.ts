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

export function getUSCodePath(
	release: string,
	ident?: string | null,
	occurrence = 1,
): string {
	const path = ident?.startsWith(IDENT_PREFIX)
		? ident
				.slice(IDENT_PREFIX.length)
				.split('/')
				.map((part) => `/${encodeURIComponent(part)}`)
				.join('')
		: '';
	return `${BASE_PATH}/${release}${path}${path && occurrence > 1 ? `~${occurrence}` : ''}`;
}

/** Reads the path parameter of the viewer, which Next.js leaves encoded */
export function parseUSCodePath(path: string[] = []): USCodeLocation {
	const [release = LATEST, ...parts] = path.map((part) => {
		try {
			return decodeURIComponent(part);
		} catch {
			return part;
		}
	});
	const [, ident = '', occurrence] =
		/^(.*?)(?:~(\d{1,4}))?$/.exec(parts.join('/')) ?? [];
	return {
		release,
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

/** Headings are stored in ASCII, where § became SS. Also removes the citation tags. */
export function formatUSCodeText(text: string | null | undefined): string {
	return (text ?? '')
		.replace(/<\/?usccite\b[^>]*>/g, '')
		.replace(/\b(?:SS){1,2}(?=\s\d)/g, (match) =>
			'§'.repeat(match.length / 2),
		)
		.trim();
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

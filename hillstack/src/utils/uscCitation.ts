const DESIGNATION =
	/^(?:[a-z]{1,2}|[ivxlcdm]+|[IVXLCDM]+|[A-Z]{1,2}|\d+[A-Za-z]{0,2}(?:-\d+)?)$/;

/** /us/usc/t42/s1395ww/d/5 is 42 U.S.C. 1395ww(d)(5) */
export function formatCitation(ident: string): string {
	const [, , , title = '', section, ...path] = ident.split('/');
	// The appendix of title 5 is t5a
	const code = `${Number.parseInt(title.slice(1), 10)} U.S.C.${title.endsWith('a') ? ' App.' : ''}`;
	if (!section) return code;
	if (!/^s\d/.test(section)) return ident.replace(/^\/us\/usc\//, '');
	// Text without a designation, such as the end of a list, counts as what it's in
	const end = path.findIndex((part) => !DESIGNATION.test(part));
	const levels = end < 0 ? path : path.slice(0, end);
	return `${code} ${section.slice(1)}${levels.map((x) => `(${x})`).join('')}`;
}

const CITATION =
	/^(\d+)\s*u\.?\s*s\.?\s*c\.?(?:\s*code)?\s*(app\.?)?\s*(?:§+|sec(?:tion|\.)?)?\s*(\d[\w-]*)((?:\s*\([\w-]+\))*)$/i;

/** The identifier of a citation such as 42 USC 1395ww(d), or null if it isn't one */
export function parseCitation(text: string): string | null {
	const input = text.trim().replace(/[–—]/g, '-');
	if (/^\/us\/usc\/t\d+a?\/\S+$/i.test(input))
		return input.replace(/\/+$/, '');
	const match = CITATION.exec(input);
	if (!match) return null;
	const [, title, appendix, section, path = ''] = match;
	const levels = [...path.matchAll(/\(([\w-]+)\)/g)].map((x) => `/${x[1]}`);
	return `/us/usc/t${title}${appendix ? 'a' : ''}/s${section}${levels.join('')}`;
}

/** Whether the ident is the path, or something inside of it */
export function isAtOrBelow(ident: string, path: string): boolean {
	const [inner, outer] = [ident.toLowerCase(), path.toLowerCase()];
	return inner === outer || inner.startsWith(`${outer}/`);
}

export type ChangeKind = 'added' | 'struck' | 'changed';

export interface SectionChange {
	ident: string;
	kind: ChangeKind;
}

/** Leaves out what is inside of something that was added or struck as a whole */
export function summarizeChanges(changes: SectionChange[]): SectionChange[] {
	const whole = new Map(
		changes
			.filter((x) => x.kind !== 'changed')
			.map((x) => [x.ident, x.kind]),
	);
	const seen = new Set<string>();
	return changes
		.filter(({ ident, kind }) => {
			const parts = ident.split('/');
			for (let length = parts.length - 1; length > 4; length--) {
				const kindAbove = whole.get(parts.slice(0, length).join('/'));
				if (kindAbove === kind) return false;
			}
			const key = `${formatCitation(ident)} ${kind}`;
			if (seen.has(key)) return false;
			seen.add(key);
			return true;
		})
		.sort((a, b) =>
			a.ident.localeCompare(b.ident, 'en', { numeric: true }),
		);
}

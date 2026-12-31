/**
 * ILIKE patterns for the content at or below paths of the US Code. /us/usc/t42/s1395
 * includes /us/usc/t42/s1395/a, but not the section /us/usc/t42/s1395a.
 *
 * The same as is_at_or_below in backend/congress_db/usc_idents.py.
 */
export function getIdentPatterns(idents: (string | null)[]): string[] {
	return idents.flatMap((ident) => {
		const path = (ident ?? '').trim().replace(/[/%]+$/, '');
		if (!path) return [];
		const escaped = path.replace(/[\\%_]/g, '\\$&');
		return [escaped, `${escaped}/%`];
	});
}

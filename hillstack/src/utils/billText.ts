export const MAX_TEXT_QUERY = 200;

export type TextRange = [number, number];

export interface TextSegment {
	text: string;
	start: number;
	found: boolean;
}

/** Splits a text where the words that were found start and end */
export function splitFound(
	text: string,
	ranges: TextRange[] = [],
): TextSegment[] {
	// Python counts an emoji as one character and JavaScript as two
	const characters = Array.from(text);
	const segments: TextSegment[] = [];
	let done = 0;
	const add = (end: number, found: boolean) => {
		if (end <= done) return;
		segments.push({
			text: characters.slice(done, end).join(''),
			start: done,
			found,
		});
		done = end;
	};
	for (const [start, end] of ranges) {
		add(start, false);
		add(end, true);
	}
	add(characters.length, false);
	return segments;
}

interface Row {
	legislation_content_id: number;
	parent_id: number | null;
	content_type: string | null;
}

export interface Outline {
	/** How deep each clause is */
	depth: Map<number, number>;
	/** The section of the bill that each clause is in, not one that it quotes */
	section: Map<number, number>;
}

/** Expects parents before their children */
export function getOutline(rows: Row[]): Outline {
	const depth = new Map<number, number>();
	const section = new Map<number, number>();
	for (const row of rows) {
		const id = row.legislation_content_id;
		const above = row.parent_id === null ? undefined : row.parent_id;
		const parentDepth = above === undefined ? undefined : depth.get(above);
		depth.set(id, parentDepth === undefined ? 0 : parentDepth + 1);
		const found =
			(above === undefined ? undefined : section.get(above)) ??
			(row.content_type === 'section' ? id : undefined);
		if (found !== undefined) section.set(id, found);
	}
	return { depth, section };
}

/** The given clauses and everything that they are in */
export function withParents(rows: Row[], ids: Iterable<number>): Set<number> {
	const parents = new Map(
		rows.map((row) => [row.legislation_content_id, row.parent_id]),
	);
	const shown = new Set<number>();
	for (const id of ids) {
		let current: number | null | undefined = id;
		while (typeof current === 'number' && !shown.has(current)) {
			shown.add(current);
			current = parents.get(current);
		}
	}
	return shown;
}

export interface ClauseGroup<T> {
	shown: boolean;
	/** The related section that hidden clauses are in */
	related?: number;
	rows: T[];
}

/**
 * Puts neighbors that are both shown or both hidden in a group. The hidden clauses
 * of each related section get their own
 */
export function groupByShown<T extends Row>(
	rows: T[],
	shown: Set<number>,
	section: Outline['section'],
	relatedSections: number[],
): ClauseGroup<T>[] {
	const isRelated = new Set(relatedSections);
	const groups: ClauseGroup<T>[] = [];
	for (const row of rows) {
		const id = row.legislation_content_id;
		const isShown = shown.has(id);
		const parent = section.get(id);
		const related =
			!isShown && parent !== undefined && isRelated.has(parent)
				? parent
				: undefined;
		const last = groups.at(-1);
		if (last?.shown === isShown && last.related === related) {
			last.rows.push(row);
		} else {
			groups.push({ shown: isShown, related, rows: [row] });
		}
	}
	return groups;
}

import { diffArrays, diffWordsWithSpace } from 'diff';
import { formatUSCodeText } from '~/utils/uscode';

// Some notes are as long as a book. Past this, the whole text is shown as replaced.
const MAX_DIFF_MS = 500;

export interface DiffPart {
	type: 'same' | 'added' | 'removed';
	text: string;
}

export interface DiffRow {
	type: 'same' | 'changed' | 'added' | 'removed';
	/** Where it is, such as (a)(2)(B), or the heading of a note */
	label: string;
	depth: number;
	parts: DiffPart[];
}

/** Something to compare. Items with the same key are versions of each other. */
export interface DiffItem {
	key: string;
	label: string;
	depth: number;
	text: string;
}

function diffText(before: string, after: string): DiffPart[] {
	if (before === after) return [{ type: 'same', text: after }];
	const parts = diffWordsWithSpace(before, after, { timeout: MAX_DIFF_MS });
	if (!parts) {
		return [
			{ type: 'removed', text: before },
			{ type: 'added', text: after },
		];
	}
	return parts.map((part) => ({
		type: part.added ? 'added' : part.removed ? 'removed' : 'same',
		text: part.value,
	}));
}

/** Lines up both lists by key, and compares the words of the items that are in both */
export function diffItems(before: DiffItem[], after: DiffItem[]): DiffRow[] {
	const rows: DiffRow[] = [];
	let [oldIndex, newIndex] = [0, 0];
	const changes = diffArrays(
		before.map((item) => item.key),
		after.map((item) => item.key),
	);
	for (const change of changes) {
		for (let i = 0; i < change.value.length; i++) {
			const oldItem = change.added ? undefined : before[oldIndex++];
			const newItem = change.removed ? undefined : after[newIndex++];
			const item = newItem ?? oldItem;
			if (!item) continue;
			const { label, depth } = item;
			if (oldItem && newItem) {
				const parts = diffText(oldItem.text, newItem.text);
				const isSame = parts.every((part) => part.type === 'same');
				const type = isSame ? 'same' : 'changed';
				rows.push({ type, label, depth, parts });
			} else {
				const type = newItem ? 'added' : 'removed';
				const parts = [{ type, text: item.text } as const];
				rows.push({ type, label, depth, parts });
			}
		}
	}
	return rows;
}

export function getContentItems(
	rows: {
		usc_content_id: number;
		parent_id: number | null;
		usc_ident: string | null;
		section_display: string | null;
		heading: string | null;
		content_str: string | null;
	}[],
): DiffItem[] {
	const depths = new Map<number, number>();
	const sectionIdent = rows[0]?.usc_ident ?? '';
	return rows
		.map((row) => {
			const parentDepth = depths.get(row.parent_id ?? -1);
			const depth = parentDepth === undefined ? 0 : parentDepth + 1;
			depths.set(row.usc_content_id, depth);
			const ident = row.usc_ident ?? '';
			return {
				key: ident,
				label: ident
					.slice(sectionIdent.length)
					.split('/')
					// Text after a list has no number, only the name of its element
					.filter((part) => part && !/^(cont|prov)[a-z]+/.test(part))
					.map((part) => `(${part})`)
					.join(''),
				depth: Math.max(0, depth - 1),
				text: [row.section_display, row.heading, row.content_str]
					.map(formatUSCodeText)
					.filter(Boolean)
					.join(' '),
			};
		})
		.filter((item) => item.text);
}

export function getNoteItems(
	notes: {
		note_type: string;
		heading: string | null;
		content_str: string | null;
	}[],
): DiffItem[] {
	return notes
		.filter((note) => note.content_str || note.heading)
		.map((note) => ({
			key: `${note.note_type} ${note.heading ?? ''}`,
			label:
				note.note_type === 'sourceCredit'
					? 'Source credit'
					: note.note_type === 'footnote'
						? 'Footnote'
						: (note.heading ?? 'Note'),
			depth: 0,
			// Some headings have no text, but one can still be added or removed
			text: note.content_str || (note.heading ?? ''),
		}));
}

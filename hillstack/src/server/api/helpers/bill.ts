import { Prisma, type PrismaClient } from 'generated/prisma/client';

/** How many unchanged neighbors to show on each side of a change */
const CONTEXT = 3;

interface ContentRow {
	usc_content_id: number;
	parent_id: number | null;
	section_display: string | null;
	heading: string | null;
	content_str: string | null;
}

export interface DiffTreeNode extends ContentRow {
	children: DiffTreeNode[];
}

/**
 * The parts of the US Code with the given content, from their titles down, with a few
 * neighbors of each. It takes two queries, however many there are.
 */
export async function buildDiffTree(
	db: PrismaClient,
	ids: number[],
): Promise<DiffTreeNode[]> {
	if (ids.length === 0) return [];

	const chains = await db.$queryRaw<ContentRow[]>(Prisma.sql`
		WITH RECURSIVE chain AS (
			SELECT usc_content_id, parent_id, section_display, heading, content_str
			FROM usc_content
			WHERE usc_content_id = ANY(${ids}::int[])
			UNION
			SELECT c.usc_content_id, c.parent_id, c.section_display, c.heading,
				c.content_str
			FROM usc_content c
			JOIN chain ON c.usc_content_id = chain.parent_id
		)
		SELECT * FROM chain
	`);

	const targets = new Set(ids);
	const parents = chains.flatMap((row) =>
		targets.has(row.usc_content_id) ? (row.parent_id ?? []) : [],
	);
	const siblings = await db.usc_content.findMany({
		where: { parent_id: { in: [...new Set(parents)] } },
		select: {
			usc_content_id: true,
			parent_id: true,
			section_display: true,
			heading: true,
			content_str: true,
		},
		orderBy: { usc_content_id: 'asc' },
	});

	const shown = new Map(chains.map((row) => [row.usc_content_id, row]));
	const byParent = new Map<number | null, ContentRow[]>();
	for (const row of siblings) {
		const list = byParent.get(row.parent_id) ?? [];
		list.push(row);
		byParent.set(row.parent_id, list);
	}
	for (const list of byParent.values()) {
		list.forEach((row, index) => {
			if (!targets.has(row.usc_content_id)) return;
			const start = Math.max(index - CONTEXT, 0);
			for (const near of list.slice(start, index + CONTEXT + 1)) {
				shown.set(near.usc_content_id, near);
			}
		});
	}

	const nodes = new Map<number, DiffTreeNode>(
		[...shown.values()]
			.sort((a, b) => a.usc_content_id - b.usc_content_id)
			.map((row) => [row.usc_content_id, { ...row, children: [] }]),
	);
	const roots: DiffTreeNode[] = [];
	for (const node of nodes.values()) {
		const parent = nodes.get(node.parent_id ?? -1);
		(parent ? parent.children : roots).push(node);
	}
	return roots;
}

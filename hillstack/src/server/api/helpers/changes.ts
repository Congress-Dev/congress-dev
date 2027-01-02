import type { PrismaClient } from 'generated/prisma/client';

export interface BillChanges {
	/** Numbers of the US Code titles that it changes, in order */
	titles: number[];
	sections: number;
}

/** What each version of a bill changes in the US Code */
export async function getChanges(
	db: PrismaClient,
	versionIds: number[],
): Promise<Map<number, BillChanges>> {
	const rows = await db.usc_content_diff.findMany({
		select: {
			version_id: true,
			usc_chapter: { select: { short_title: true } },
		},
		where: { version_id: { in: versionIds } },
		distinct: ['version_id', 'usc_section_id'],
	});
	const result = new Map<number, BillChanges>();
	for (const row of rows) {
		if (row.version_id === null) continue;
		const changes = result.get(row.version_id) ?? {
			titles: [],
			sections: 0,
		};
		changes.sections += 1;
		const title = Number.parseInt(row.usc_chapter.short_title ?? '', 10);
		if (title && !changes.titles.includes(title)) {
			changes.titles.push(title);
			changes.titles.sort((a, b) => a - b);
		}
		result.set(row.version_id, changes);
	}
	return result;
}

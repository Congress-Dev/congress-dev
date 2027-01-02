import { Box, Typography } from '@mui/material';
import { formatUSCodeText } from '~/utils/uscode';
import { USCodeText } from './linkedText';

interface ContentRow {
	usc_content_id: number;
	parent_id: number | null;
	section_display: string | null;
	heading: string | null;
	usc_ident: string | null;
	content_str: string | null;
	links: unknown;
}

/** The text of a section. Rows have to be in document order, parents first. */
export function USCodeContent({
	rows,
	release,
}: {
	rows: ContentRow[];
	release: string;
}) {
	const depths = new Map<number, number>();
	return rows.map((row) => {
		const parentDepth = depths.get(row.parent_id ?? -1);
		const depth = parentDepth === undefined ? 0 : parentDepth + 1;
		depths.set(row.usc_content_id, depth);
		// The page already shows the heading of the section itself
		const display = depth ? formatUSCodeText(row.section_display) : '';
		const heading = depth ? formatUSCodeText(row.heading) : '';
		const text = formatUSCodeText(row.content_str);
		if (!display && !heading && !text) return null;

		// Text that continues a list belongs to the item that the list is in
		const indent = Math.max(0, display || heading ? depth - 1 : depth - 2);
		return (
			<Typography
				component='div'
				// References to part of a section scroll here
				id={row.usc_ident ?? undefined}
				key={row.usc_content_id}
				sx={{
					maxWidth: '75ch',
					lineHeight: 1.7,
					scrollMarginTop: 80,
					ml: { xs: indent * 1.5, md: indent * 3 },
					mb: 1,
					overflowWrap: 'anywhere',
				}}
			>
				{(display || heading) && (
					<Box component='span' sx={{ fontWeight: 'bold', mr: 0.75 }}>
						{`${display} ${heading}`.trim()}
					</Box>
				)}
				<USCodeText
					links={row.links}
					release={release}
					text={row.content_str}
				/>
			</Typography>
		);
	});
}

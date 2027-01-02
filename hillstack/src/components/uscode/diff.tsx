import { Box, Typography } from '@mui/material';
import type { DiffPart, DiffRow } from '~/server/uscodeDiff';
import { colors } from '~/theme/tokens';

const PART_STYLES = {
	added: { bgcolor: colors.added, textDecoration: 'underline' },
	removed: { bgcolor: colors.removed },
};

function Part({ part }: { part: DiffPart }) {
	if (part.type === 'same') return part.text;
	return (
		<Box
			component={part.type === 'added' ? 'ins' : 'del'}
			sx={{ ...PART_STYLES[part.type], color: 'inherit' }}
		>
			{part.text}
		</Box>
	);
}

function Row({ row }: { row: DiffRow }) {
	return (
		<Box sx={{ ml: { xs: row.depth * 1, md: row.depth * 3 }, mb: 1.5 }}>
			{row.label && (
				<Typography color='text.secondary' variant='caption'>
					{row.label}
				</Typography>
			)}
			<Typography
				component='div'
				sx={{ whiteSpace: 'pre-line', overflowWrap: 'anywhere' }}
				variant='body2'
			>
				{row.parts.map((part, index) => (
					<Part key={index} part={part} />
				))}
			</Typography>
		</Box>
	);
}

/** Changed rows in full, with the unchanged ones between them collapsed */
export function USCodeDiff({ rows }: { rows: DiffRow[] }) {
	const groups: { isSame: boolean; rows: DiffRow[] }[] = [];
	for (const row of rows) {
		const isSame = row.type === 'same';
		const last = groups.at(-1);
		if (last?.isSame === isSame) last.rows.push(row);
		else groups.push({ isSame, rows: [row] });
	}
	return groups.map((group, index) => {
		const content = group.rows.map((row, rowIndex) => (
			<Row key={rowIndex} row={row} />
		));
		if (!group.isSame) return <Box key={index}>{content}</Box>;
		return (
			<Box component='details' key={index} sx={{ mb: 1.5 }}>
				<Typography
					color='text.secondary'
					component='summary'
					sx={{ cursor: 'pointer', mb: 1 }}
					variant='body2'
				>
					{group.rows.length} unchanged
				</Typography>
				{content}
			</Box>
		);
	});
}

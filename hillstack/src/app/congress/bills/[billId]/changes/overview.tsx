import { Box, Card, Link as MuiLink, Typography } from '@mui/material';
import Link from 'next/link';
import type { RouterOutputs } from '~/trpc/react';

type Section = RouterOutputs['bill']['diffSections'][number];

/** Titles with no more sections than this have them named, as riders tend to be small */
const FEW_SECTIONS = 3;

const plural = (count: number, word: string) =>
	`${count.toLocaleString('en-US')} ${word}${count === 1 ? '' : 's'}`;

const sectionName = (x: Section) =>
	`${x.usc_section.section_display ?? ''} ${x.usc_section.heading ?? ''}`.trim();

/** How much of each title the bill changes, most first */
export function TitleOverview({
	titles,
	open,
}: {
	titles: Map<string, Section[]>;
	open: boolean;
}) {
	const rows = [...titles]
		.map(([title, sections]) => ({
			title,
			sections,
			changes: sections.reduce((sum, x) => sum + x.changes, 0),
		}))
		.sort((a, b) => b.changes - a.changes);
	const most = rows[0]?.changes ?? 1;

	return (
		<Card component='details' open={open} sx={{ mb: 2, px: 2, py: 1 }}>
			<Typography component='summary' sx={{ cursor: 'pointer' }}>
				{`Overview: ${plural(rows.length, 'title')} of the US Code changed`}
			</Typography>
			<Typography color='textSecondary' sx={{ my: 1 }} variant='body2'>
				A title that is barely changed may point to a rider. Parts of
				the bill that don't amend the US Code aren't counted.
			</Typography>
			{rows.map(({ title, sections, changes }) => (
				<Box key={title} sx={{ py: 0.75 }}>
					<Box
						sx={{
							display: 'flex',
							flexWrap: 'wrap',
							justifyContent: 'space-between',
							columnGap: 2,
						}}
					>
						<MuiLink
							component={Link}
							href={`?section=${sections[0]?.usc_section_id}`}
							scroll={false}
							underline='hover'
							variant='body2'
						>
							{`Title ${title}`}
						</MuiLink>
						<Typography color='textSecondary' variant='body2'>
							{`${plural(sections.length, 'section')}, ${plural(changes, 'change')}`}
						</Typography>
					</Box>
					<Box
						sx={{
							height: 6,
							minWidth: 2,
							width: `${(changes / most) * 100}%`,
							bgcolor: 'primary.main',
							borderRadius: 1,
						}}
					/>
					{sections.length <= FEW_SECTIONS &&
						sections.map((x) => (
							<MuiLink
								component={Link}
								href={`?section=${x.usc_section_id}`}
								key={x.usc_section_id}
								scroll={false}
								sx={{ display: 'block', ml: 2 }}
								underline='hover'
								variant='body2'
							>
								{sectionName(x)}
							</MuiLink>
						))}
				</Box>
			))}
		</Card>
	);
}

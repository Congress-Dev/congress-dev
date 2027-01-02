import InfoOutlineIcon from '@mui/icons-material/InfoOutline';
import { Box, Link as MuiLink, Tooltip, Typography } from '@mui/material';
import Link from 'next/link';
import type { RouterOutputs } from '~/trpc/react';
import { splitFound, type TextRange } from '~/utils/billText';
import { formatUSCodeText, getUSCodePath, LATEST } from '~/utils/uscode';

type Text = NonNullable<RouterOutputs['bill']['text']>;
type SearchResult = RouterOutputs['bill']['searchText'];
export type ClauseRow = Text['legislation_content'][number];
export type ClauseMatch = SearchResult['clauses'][number];
export type CodeMatch = SearchResult['code'][number];

const mono = { fontFamily: 'monospace', fontSize: '12px' };

function Found({ text, ranges }: { text: string; ranges?: TextRange[] }) {
	return splitFound(text, ranges).map((segment) =>
		segment.found ? (
			<Box
				component='mark'
				key={segment.start}
				sx={{ bgcolor: 'warning.light', color: 'common.black' }}
			>
				{segment.text}
			</Box>
		) : (
			segment.text
		),
	);
}

/** Why a clause was found that doesn't have the words itself */
function CodeChange({ match }: { match: CodeMatch }) {
	const title = match.title?.replace(/^0+/, '');
	return (
		<Typography
			sx={{
				...mono,
				fontFamily: undefined,
				ml: 3,
				my: 0.5,
				pl: 1,
				borderLeft: 2,
				borderColor: 'warning.light',
			}}
		>
			Changes{' '}
			<MuiLink
				component={Link}
				href={getUSCodePath(LATEST, match.usc_ident)}
			>
				{title} U.S.C. § {match.number}
			</MuiLink>{' '}
			({formatUSCodeText(match.heading)}):{' '}
			<Box component='span' sx={{ color: 'text.secondary' }}>
				<Found ranges={match.excerpt_ranges} text={match.excerpt} />
			</Box>
		</Typography>
	);
}

export function Clause({
	clause,
	depth,
	match,
	code = [],
}: {
	clause: ClauseRow;
	depth: number;
	match?: ClauseMatch;
	code?: CodeMatch[];
}) {
	if (!clause.heading && !clause.content_str && code.length === 0) {
		return null;
	}

	const isSection = depth === 1;
	const color = isSection ? { color: 'primary' } : {};
	const summary = clause.legislation_content_summary
		.map((x) => x.summary)
		.join(' ');

	return (
		<Box
			id={`clause-${clause.legislation_content_id}`}
			sx={{
				ml: { xs: depth * 0.5 + 0.5, md: depth * 2 + 2 },
				scrollMarginTop: '80px',
			}}
		>
			<Box sx={{ display: 'flex', alignItems: 'center' }}>
				{isSection && summary ? (
					<Tooltip arrow placement='right-start' title={summary}>
						<InfoOutlineIcon
							color='primary'
							sx={{ fontSize: '18px', mr: 1, ml: -2.5 }}
						/>
					</Tooltip>
				) : null}
				<Box sx={{ display: 'flex' }}>
					<Typography
						sx={{ ...mono, mr: 0.5 }}
						variant='subtitle2'
						{...color}
					>
						{clause.section_display}
					</Typography>
					<Typography
						sx={{ ...mono, flex: 1 }}
						variant={isSection ? 'subtitle2' : 'subtitle1'}
						{...color}
					>
						{clause.heading ? (
							<Found
								ranges={match?.heading_ranges}
								text={clause.heading}
							/>
						) : (
							<Found
								ranges={match?.content_ranges}
								text={clause.content_str ?? ''}
							/>
						)}
					</Typography>
				</Box>
			</Box>
			{clause.heading && clause.content_str && (
				<Typography sx={{ ...mono, ml: 3 }}>
					<Found
						ranges={match?.content_ranges}
						text={clause.content_str}
					/>
				</Typography>
			)}
			{code.map((x) => (
				<CodeChange key={x.usc_section_id} match={x} />
			))}
		</Box>
	);
}

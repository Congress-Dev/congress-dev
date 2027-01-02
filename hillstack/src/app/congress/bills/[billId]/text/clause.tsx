import InfoOutlineIcon from '@mui/icons-material/InfoOutline';
import { Box, Link as MuiLink, Tooltip, Typography } from '@mui/material';
import Link from 'next/link';
import { colors } from '~/theme/tokens';
import type { RouterOutputs } from '~/trpc/react';
import { splitFound, type TextRange } from '~/utils/billText';
import { formatUSCodeText, getUSCodePath, LATEST } from '~/utils/uscode';

type Text = NonNullable<RouterOutputs['bill']['text']>;
type SearchResult = RouterOutputs['bill']['searchText'];
export type ClauseRow = Text['legislation_content'][number];
export type ClauseMatch = SearchResult['clauses'][number];
export type CodeMatch = SearchResult['code'][number];

function Found({ text, ranges }: { text: string; ranges?: TextRange[] }) {
	return splitFound(text, ranges).map((segment) =>
		segment.found ? (
			<Box
				component='mark'
				key={segment.start}
				sx={{
					bgcolor: colors.found,
					color: 'inherit',
					borderBottom: 2,
					borderColor: colors.gold,
				}}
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
			sx={{ my: 1, pl: 1.5, borderLeft: 3, borderColor: colors.gold }}
			variant='body2'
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

	const isHeading = depth === 1;
	const summary = clause.legislation_content_summary
		.map((x) => x.summary)
		.join(' ');

	return (
		<Box
			id={`clause-${clause.legislation_content_id}`}
			sx={{
				ml: { xs: depth * 1, md: depth * 3 },
				mb: isHeading ? 0.5 : 1,
				mt: isHeading ? 3 : 0,
				scrollMarginTop: '80px',
			}}
		>
			<Box
				component={isHeading ? 'h2' : 'div'}
				sx={{
					m: 0,
					fontSize: isHeading ? '1.125rem' : 'inherit',
					fontWeight: clause.heading ? 700 : 400,
				}}
			>
				{clause.section_display}{' '}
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
				{isHeading && summary ? (
					<Tooltip arrow title={summary}>
						<InfoOutlineIcon
							color='primary'
							sx={{
								fontSize: 18,
								ml: 1,
								verticalAlign: 'middle',
							}}
							tabIndex={0}
							titleAccess='Summary of this section'
						/>
					</Tooltip>
				) : null}
			</Box>
			{clause.heading && clause.content_str && (
				<Box>
					<Found
						ranges={match?.content_ranges}
						text={clause.content_str}
					/>
				</Box>
			)}
			{code.map((x) => (
				<CodeChange key={x.usc_section_id} match={x} />
			))}
		</Box>
	);
}

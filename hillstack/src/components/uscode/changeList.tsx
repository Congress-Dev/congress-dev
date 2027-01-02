'use client';

import {
	Box,
	Checkbox,
	FormControlLabel,
	Link as MuiLink,
	Typography,
} from '@mui/material';
import Link from 'next/link';
import { useState } from 'react';
import { TitleNumber } from '~/components/ui';
import { colors } from '~/theme/tokens';
import type { RouterOutputs } from '~/trpc/react';
import {
	formatUSCodeHeading,
	getUSCodeComparePath,
	titleCase,
} from '~/utils/uscode';

type Change = RouterOutputs['uscode']['compare']['changes'][number];

const KINDS = {
	added: { label: 'Added', bgcolor: colors.added, color: colors.addedText },
	removed: {
		label: 'Removed',
		bgcolor: colors.removed,
		color: colors.removedText,
	},
	text: { label: 'Text changed', bgcolor: colors.gold, color: colors.ink },
	notes: { label: 'Only notes', bgcolor: colors.strip, color: colors.muted },
} as const;

/** The changed sections of a comparison by title */
export function ChangeList({
	changes,
	from,
	to,
}: {
	changes: Change[];
	from: string;
	to: string;
}) {
	const [showNotes, setShowNotes] = useState(false);
	const count = (kind: Change['change']) =>
		changes.filter((change) => change.change === kind).length;
	const titles = new Map<string, Change[]>();
	for (const change of changes) {
		if (change.change === 'notes' && !showNotes) continue;
		const title = `${change.short_title}|${change.long_title}`;
		titles.set(title, [...(titles.get(title) ?? []), change]);
	}

	return (
		<>
			<Typography sx={{ fontWeight: 700 }}>
				{count('text')} sections with changed text, {count('added')}{' '}
				added and {count('removed')} removed.
			</Typography>
			{count('notes') > 0 && (
				<FormControlLabel
					control={
						<Checkbox
							checked={showNotes}
							onChange={(_, checked) => setShowNotes(checked)}
							size='small'
						/>
					}
					label={`Show ${count('notes')} sections where only notes or source credits changed`}
					slotProps={{ typography: { variant: 'body2' } }}
				/>
			)}
			{[...titles].map(([title, items]) => {
				const [number = '', name = ''] = title.split('|');
				return (
					<Box key={title} sx={{ mt: 4 }}>
						<Box
							sx={{
								display: 'flex',
								alignItems: 'center',
								gap: 2,
								mb: 1.5,
							}}
						>
							<TitleNumber lit number={number} />
							<Typography variant='h2'>
								{titleCase(name)}
							</Typography>
						</Box>
						<Box
							component='ul'
							sx={{ listStyle: 'none', m: 0, p: 0 }}
						>
							{items.map((item) => (
								<Box
									component='li'
									key={`${item.usc_ident}~${item.occurrence}`}
									sx={{
										display: 'flex',
										flexWrap: 'wrap',
										columnGap: 2,
										rowGap: 0.5,
										alignItems: 'center',
										py: 1.25,
										borderTop: `1px solid ${colors.line}`,
									}}
								>
									<Box
										component='span'
										sx={{
											width: 112,
											flexShrink: 0,
											textAlign: 'center',
											fontSize: '0.8125rem',
											fontWeight: 700,
											bgcolor: KINDS[item.change].bgcolor,
											color: KINDS[item.change].color,
										}}
									>
										{KINDS[item.change].label}
									</Box>
									<MuiLink
										component={Link}
										href={getUSCodeComparePath(
											{ from, to },
											item.usc_ident,
											item.occurrence,
										)}
										prefetch={false}
										sx={{ flex: '1 1 240px' }}
									>
										{formatUSCodeHeading(item)}
									</MuiLink>
								</Box>
							))}
						</Box>
					</Box>
				);
			})}
		</>
	);
}

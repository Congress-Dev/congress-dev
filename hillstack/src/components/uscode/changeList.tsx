'use client';

import {
	Box,
	Checkbox,
	Chip,
	FormControlLabel,
	Link as MuiLink,
	Typography,
} from '@mui/material';
import Link from 'next/link';
import { useState } from 'react';
import type { RouterOutputs } from '~/trpc/react';
import { formatUSCodeHeading, getUSCodeComparePath } from '~/utils/uscode';

type Change = RouterOutputs['uscode']['compare']['changes'][number];

const KINDS = {
	added: { label: 'Added', color: 'success' },
	removed: { label: 'Removed', color: 'error' },
	text: { label: 'Text changed', color: 'primary' },
	notes: { label: 'Only notes', color: 'default' },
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
		const title = `${change.short_title} - ${change.long_title}`;
		titles.set(title, [...(titles.get(title) ?? []), change]);
	}

	return (
		<>
			<Typography variant='body2'>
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
			{[...titles].map(([title, items]) => (
				<Box key={title} sx={{ mt: 2 }}>
					<Typography component='h2' variant='subtitle1'>
						{title}
					</Typography>
					<Box component='ul' sx={{ listStyle: 'none', m: 0, p: 0 }}>
						{items.map((item) => (
							<Box
								component='li'
								key={`${item.usc_ident}~${item.occurrence}`}
								sx={{
									display: 'flex',
									gap: 1.5,
									alignItems: 'center',
									py: 0.5,
								}}
							>
								<Chip
									color={KINDS[item.change].color}
									label={KINDS[item.change].label}
									size='small'
									sx={{ width: 104, flexShrink: 0 }}
									variant='outlined'
								/>
								<MuiLink
									component={Link}
									href={getUSCodeComparePath(
										{ from, to },
										item.usc_ident,
										item.occurrence,
									)}
									prefetch={false}
									underline='hover'
									variant='body2'
								>
									{formatUSCodeHeading(item)}
								</MuiLink>
							</Box>
						))}
					</Box>
				</Box>
			))}
		</>
	);
}

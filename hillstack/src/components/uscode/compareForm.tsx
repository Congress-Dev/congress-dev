'use client';

import { Box } from '@mui/material';
import { useRouter } from 'next/navigation';
import { getUSCodeComparePath } from '~/utils/uscode';
import { type ReleaseOption, ReleaseSelect } from './releasePicker';

/** Chooses the two releases, and stays on the same section */
export function CompareForm({
	releases,
	from,
	to,
	ident = null,
	occurrence = 1,
}: {
	releases: ReleaseOption[];
	from: string;
	to: string;
	ident?: string | null;
	occurrence?: number;
}) {
	const router = useRouter();
	const open = (pair: { from: string; to: string }) =>
		router.push(getUSCodeComparePath(pair, ident, occurrence));
	return (
		<Box sx={{ display: 'flex', flexWrap: 'wrap', gap: 2, my: 2 }}>
			<ReleaseSelect
				label='From'
				onChange={(slug) => open({ from: slug, to })}
				releases={releases}
				value={from}
			/>
			<ReleaseSelect
				label='To'
				onChange={(slug) => open({ from, to: slug })}
				releases={releases}
				value={to}
			/>
		</Box>
	);
}

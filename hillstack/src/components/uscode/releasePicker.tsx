'use client';

import { MenuItem, TextField } from '@mui/material';
import { useRouter } from 'next/navigation';
import { formatReleaseDate, getUSCodePath } from '~/utils/uscode';

export interface ReleaseOption {
	slug: string;
	short_title: string | null;
	effective_date: Date | null;
}

export function ReleaseSelect({
	label = 'Release',
	releases,
	value,
	onChange,
}: {
	label?: string;
	releases: ReleaseOption[];
	value: string;
	onChange: (slug: string) => void;
}) {
	return (
		<TextField
			label={label}
			onChange={(event) => onChange(event.target.value)}
			select
			size='small'
			sx={{ width: { xs: '100%', sm: 'auto' }, minWidth: { sm: 260 } }}
			value={value}
		>
			{releases.map((release) => (
				<MenuItem key={release.slug} value={release.slug}>
					{release.short_title} (
					{formatReleaseDate(release.effective_date)})
				</MenuItem>
			))}
		</TextField>
	);
}

/** Opens the same section in another release */
export function ReleasePicker({
	releases,
	value,
	ident,
	occurrence,
}: {
	releases: ReleaseOption[];
	value: string;
	ident: string | null;
	occurrence: number;
}) {
	const router = useRouter();
	return (
		<ReleaseSelect
			onChange={(slug) =>
				router.push(getUSCodePath(slug, ident, occurrence))
			}
			releases={releases}
			value={value}
		/>
	);
}

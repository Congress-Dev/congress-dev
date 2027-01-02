import { Alert, Box, Link as MuiLink, Typography } from '@mui/material';
import type { Metadata } from 'next';
import Link from 'next/link';
import { notFound } from 'next/navigation';
import { PageBand, PageContainer } from '~/components/ui';
import { ChangeList, CompareForm, USCodeDiff } from '~/components/uscode';
import { api } from '~/trpc/server';
import {
	formatUSCodeHeading,
	getUSCodeComparePath,
	getUSCodePath,
	parseIdentPath,
} from '~/utils/uscode';

export const metadata: Metadata = {
	title: 'Compare releases of the US Code - Congress.dev',
};

interface PageProps {
	params: Promise<{ path?: string[] }>;
	searchParams: Promise<{
		from?: string | string[];
		to?: string | string[];
	}>;
}

interface Releases {
	from?: string;
	to?: string;
}

function NoReleases({ from, to }: Releases) {
	// A wrong address, instead of too few releases
	if (from || to) notFound();
	return (
		<Alert severity='info'>
			There are no two releases that can be compared yet.
		</Alert>
	);
}

async function ReleaseComparison(input: Releases) {
	const { releases, pair, changes } = await api.uscode.compare(input);
	if (!pair) return <NoReleases {...input} />;
	const slugs = { from: pair.from.slug, to: pair.to.slug };
	return (
		<>
			<PageBand
				eyebrow={<Link href='/congress/uscode'>US Code</Link>}
				title='Compare releases'
			/>
			<PageContainer sx={{ py: 3 }}>
				<CompareForm releases={releases} {...slugs} />
				{changes.length > 0 ? (
					<ChangeList changes={changes} {...slugs} />
				) : (
					<Alert severity='info'>
						These releases have the same text.
					</Alert>
				)}
			</PageContainer>
		</>
	);
}

async function SectionComparison({
	ident,
	occurrence,
	...input
}: Releases & { ident: string; occurrence: number }) {
	const { releases, pair, section } = await api.uscode.compareSection({
		...input,
		ident,
		occurrence,
	});
	if (!pair) return <NoReleases {...input} />;
	const slugs = { from: pair.from.slug, to: pair.to.slug };
	const isChanged = section?.content.some((row) => row.type !== 'same');
	const hasChangedNotes = section?.notes.some((row) => row.type !== 'same');
	return (
		<PageContainer sx={{ py: 3 }}>
			<Box sx={{ display: 'flex', flexWrap: 'wrap', gap: 2, mb: 1 }}>
				<MuiLink
					component={Link}
					href={getUSCodeComparePath(slugs)}
					underline='hover'
					variant='body2'
				>
					All changes
				</MuiLink>
				{section && (
					<MuiLink
						component={Link}
						href={getUSCodePath(
							section.inTo ? slugs.to : slugs.from,
							section.usc_ident,
							occurrence,
						)}
						underline='hover'
						variant='body2'
					>
						Full section with notes
					</MuiLink>
				)}
			</Box>
			<Typography component='h1' sx={{ mb: 2 }} variant='h2'>
				{section
					? formatUSCodeHeading(section)
					: ident.replace('/us/usc/', '')}
			</Typography>
			<CompareForm
				ident={ident}
				occurrence={occurrence}
				releases={releases}
				{...slugs}
			/>
			{!section ? (
				<Alert severity='info'>
					This section is in neither of these releases.
				</Alert>
			) : (
				<>
					{!section.inFrom && (
						<Alert severity='success' sx={{ mb: 2 }}>
							This section was added.
						</Alert>
					)}
					{!section.inTo && (
						<Alert severity='error' sx={{ mb: 2 }}>
							This section was removed.
						</Alert>
					)}
					{!isChanged && (
						<Alert severity='info' sx={{ mb: 2 }}>
							{hasChangedNotes
								? 'Only the notes or source credit changed.'
								: 'Nothing changed between these releases.'}
						</Alert>
					)}
					<USCodeDiff rows={section.content} />
					{section.notes.length > 0 && (
						<>
							<Typography
								component='h2'
								sx={{ mt: 3, mb: 1 }}
								variant='subtitle1'
							>
								Notes
							</Typography>
							<USCodeDiff rows={section.notes} />
						</>
					)}
				</>
			)}
		</PageContainer>
	);
}

export default async function USCodeComparePage({
	params,
	searchParams,
}: PageProps) {
	const { ident, occurrence } = parseIdentPath((await params).path);
	const query = await searchParams;
	const [from, to] = [query.from, query.to].flatMap((value) =>
		Array.isArray(value) ? value.slice(0, 1) : [value],
	);
	return ident ? (
		<SectionComparison
			from={from}
			ident={ident}
			occurrence={occurrence}
			to={to}
		/>
	) : (
		<ReleaseComparison from={from} to={to} />
	);
}

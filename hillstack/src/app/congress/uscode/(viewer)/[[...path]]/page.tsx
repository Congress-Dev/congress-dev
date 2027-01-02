import {
	Alert,
	Box,
	Breadcrumbs,
	Link as MuiLink,
	Typography,
} from '@mui/material';
import type { Metadata } from 'next';
import Link from 'next/link';
import { notFound } from 'next/navigation';
import { TitleNumber } from '~/components/ui';
import { ReleasePicker, USCodeContent, USCodeNotes } from '~/components/uscode';
import { colors } from '~/theme/tokens';
import type { RouterOutputs } from '~/trpc/react';
import { api } from '~/trpc/server';
import {
	formatUSCodeHeading,
	getTitleIdent,
	getUSCodeComparePath,
	getUSCodePath,
	LATEST,
	parseUSCodePath,
	titleCase,
} from '~/utils/uscode';

interface PageProps {
	params: Promise<{ path?: string[] }>;
}

export async function generateMetadata({
	params,
}: PageProps): Promise<Metadata> {
	const { ident } = parseUSCodePath((await params).path);
	const [title, ...rest] = ident?.split('/').slice(3) ?? [];
	const name = title
		? [title.slice(1).toUpperCase(), 'U.S.C.', rest.at(-1)]
				.join(' ')
				.replace(/ s(\d)/, ' § $1')
		: 'United States Code';
	return { title: `${name.trim()} - Congress.dev` };
}

function EntryList({
	items,
}: {
	items: { href: string; key: number; label: string }[];
}) {
	return (
		<Box component='ul' sx={{ listStyle: 'none', m: 0, p: 0 }}>
			{items.map((item) => (
				<Box
					component='li'
					key={item.key}
					sx={{ py: 1, borderTop: `1px solid ${colors.line}` }}
				>
					<MuiLink component={Link} href={item.href} prefetch={false}>
						{item.label}
					</MuiLink>
				</Box>
			))}
		</Box>
	);
}

async function TitleList({ release }: { release: string }) {
	const titles = await api.uscode.titles({ release });
	return (
		<Box
			component='ul'
			sx={{
				listStyle: 'none',
				m: 0,
				p: 0,
				display: 'grid',
				columnGap: 3,
				gridTemplateColumns: { xs: '1fr', sm: '1fr 1fr' },
			}}
		>
			{(titles ?? []).map((title) => (
				<Box
					component='li'
					key={title.usc_chapter_id}
					sx={{
						display: 'flex',
						alignItems: 'center',
						gap: 1.5,
						py: 1,
						borderTop: `1px solid ${colors.line}`,
					}}
				>
					<TitleNumber number={title.short_title ?? ''} />
					<MuiLink
						component={Link}
						href={getUSCodePath(
							release,
							getTitleIdent(title.short_title ?? ''),
						)}
						prefetch={false}
					>
						{titleCase(title.long_title ?? '')}
					</MuiLink>
				</Box>
			))}
		</Box>
	);
}

async function Entry({
	entry,
	release,
	ident,
}: {
	entry: RouterOutputs['uscode']['entry'];
	release: string;
	ident: string;
}) {
	if (!entry?.found) {
		return (
			<Alert severity='info'>
				{ident.replace('/us/usc/', '')} is not in this release. It may
				be in another one, or have another number.
			</Alert>
		);
	}
	const { title, section, parents, content, notes } = entry;
	const titleName = `${title.short_title} - ${titleCase(title.long_title ?? '')}`;
	const children =
		section?.content_type === 'section'
			? []
			: await api.uscode.children({
					chapterId: title.usc_chapter_id,
					parentId: section?.usc_section_id ?? null,
				});

	return (
		<>
			{section && (
				<Breadcrumbs maxItems={5} sx={{ mb: 1 }}>
					<MuiLink
						component={Link}
						href={getUSCodePath(
							release,
							getTitleIdent(title.short_title ?? ''),
						)}
						variant='body2'
					>
						{titleName}
					</MuiLink>
					{parents.map((parent) => (
						<MuiLink
							component={Link}
							href={getUSCodePath(
								release,
								parent.usc_ident,
								parent.occurrence ?? 1,
							)}
							key={parent.usc_section_id}
							variant='body2'
						>
							{formatUSCodeHeading(parent)}
						</MuiLink>
					))}
				</Breadcrumbs>
			)}
			<Typography component='h1' gutterBottom variant='h2'>
				{section ? formatUSCodeHeading(section) : titleName}
			</Typography>
			<EntryList
				items={children.map((child) => ({
					href: getUSCodePath(
						release,
						child.usc_ident,
						child.occurrence ?? 1,
					),
					key: child.usc_section_id,
					label: formatUSCodeHeading(child),
				}))}
			/>
			<USCodeContent release={release} rows={content} />
			<USCodeNotes notes={notes} release={release} />
		</>
	);
}

export default async function USCodePage({ params }: PageProps) {
	const { release, ident, occurrence } = parseUSCodePath((await params).path);
	const releases = await api.uscode.releases();
	if (releases.length === 0) {
		return (
			<Alert severity='info'>
				No release of the US Code has been imported yet.
			</Alert>
		);
	}
	const current =
		release === LATEST
			? releases[0]
			: releases.find((item) => item.slug === release);
	if (!current) notFound();
	const entry = ident
		? await api.uscode.entry({ release, ident, occurrence })
		: null;
	const isSection =
		!!entry?.found && entry.section?.content_type === 'section';

	return (
		<>
			<Box
				sx={{
					display: 'flex',
					flexWrap: 'wrap',
					gap: 2,
					alignItems: 'center',
					justifyContent: 'space-between',
					mb: 3,
					p: 2,
					bgcolor: colors.band,
					borderBottom: `4px solid ${colors.navy}`,
				}}
			>
				<Typography
					component={ident ? 'div' : 'h1'}
					variant={ident ? 'subtitle1' : 'h1'}
				>
					United States Code
				</Typography>
				<Box
					sx={{
						display: 'flex',
						flexWrap: 'wrap',
						gap: 2,
						alignItems: 'center',
						minWidth: 0,
						width: { xs: '100%', sm: 'auto' },
					}}
				>
					{current.parser_version !== null && (
						<MuiLink
							component={Link}
							href={getUSCodeComparePath(
								{ to: current.slug },
								isSection ? ident : null,
								occurrence,
							)}
							prefetch={false}
							variant='body2'
						>
							{isSection
								? 'Compare this section'
								: 'Compare releases'}
						</MuiLink>
					)}
					<ReleasePicker
						ident={ident}
						occurrence={occurrence}
						releases={releases}
						value={current.slug}
					/>
				</Box>
			</Box>
			{ident ? (
				<Entry entry={entry} ident={ident} release={release} />
			) : (
				<TitleList release={release} />
			)}
		</>
	);
}

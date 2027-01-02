import { Box, Chip, Typography } from '@mui/material';
import type { Params } from 'next/dist/server/request/params';
import Link from 'next/link';
import {
	CodeShelf,
	type LitTitle,
	PartyTag,
	SectionHeading,
	VoteBar,
} from '~/components/ui';
import { BillVersionEnum } from '~/enums';
import { colors } from '~/theme/tokens';
import { api, HydrateClient } from '~/trpc/server';

const day = (date: Date | null | undefined) =>
	date?.toLocaleDateString('en-US', { timeZone: 'UTC' }) ?? '';

const plural = (count: number, word: string) =>
	`${count.toLocaleString('en-US')} ${word}${count === 1 ? '' : 's'}`;

const line = `1px solid ${colors.line}`;

export default async function BillOverviewPage({
	params,
}: {
	params: Promise<Params>;
}) {
	const { billId } = await params;
	const id = Number(billId as string);
	const [data, sections] = await Promise.all([
		api.bill.get({ id }),
		api.bill.diffSections({ id }),
	]);

	const latestVersion =
		data.legislation_version[data.legislation_version.length - 1];
	const summary =
		latestVersion?.legislation_content[0]?.legislation_content_summary[0]
			?.summary;
	const cosponsors = data.legislation_sponsorship.filter(
		(sponsor) => sponsor.cosponsor,
	);
	const tags = latestVersion?.legislation_version_tag[0]?.tags ?? [];
	const areas = data.legislative_policy_area_association.flatMap(
		(assc) => assc.legislative_policy_area?.name ?? [],
	);

	const titles = new Map<
		number,
		{ name: string; sections: number; changes: number }
	>();
	for (const section of sections) {
		const number = Number.parseInt(
			section.usc_chapter.short_title ?? '',
			10,
		);
		const title = titles.get(number) ?? {
			name: section.usc_chapter.long_title ?? '',
			sections: 0,
			changes: 0,
		};
		title.sections += 1;
		title.changes += section.changes;
		titles.set(number, title);
	}
	const lit = new Map<number, LitTitle>(
		[...titles].map(([number, title]) => [
			number,
			{
				count: title.changes,
				label: `Title ${number}, ${title.name}: ${plural(title.sections, 'section')}, ${plural(title.changes, 'change')}`,
				href: `/congress/bills/${id}/changes`,
			},
		]),
	);
	const most = [...sections]
		.sort((a, b) => b.changes - a.changes)
		.slice(0, 6);

	const history = [
		...data.legislation_version.map((version) => ({
			key: `v${version.legislation_version_id}`,
			date: version.effective_date,
			text: version.legislation_version
				? `Bill text: ${BillVersionEnum[version.legislation_version]}`
				: 'A version of unknown kind',
		})),
		...data.legislation_action.map((action) => ({
			key: `a${action.legislation_action_id}`,
			date: action.action_date,
			text: action.text ?? 'Unknown action',
		})),
	].sort(
		(a, b) =>
			(a.date?.getTime() ?? Number.POSITIVE_INFINITY) -
			(b.date?.getTime() ?? Number.POSITIVE_INFINITY),
	);

	return (
		<HydrateClient>
			{sections.length > 0 && (
				<Box component='section' sx={{ mb: 5 }}>
					<Typography sx={{ mb: 0.5 }} variant='h2'>
						It {data.signed ? 'changed' : 'would change'}{' '}
						{plural(sections.length, 'section')} across{' '}
						{plural(titles.size, 'title')} of the US Code
					</Typography>
					<Typography color='textSecondary' sx={{ mb: 2 }}>
						Taller books have more changes.
					</Typography>
					<CodeShelf height={260} lit={lit} scale />
				</Box>
			)}

			<Box
				sx={{
					display: 'grid',
					gap: 6,
					gridTemplateColumns: { xs: '1fr', md: '3fr 2fr' },
				}}
			>
				<Box sx={{ minWidth: 0 }}>
					<SectionHeading title='Summary' />
					<Typography sx={{ mb: 4 }}>
						{summary ?? 'No summary was found for this bill.'}
					</Typography>

					{most.length > 0 && (
						<Box sx={{ mb: 4 }}>
							<SectionHeading
								action={
									<Link
										href={`/congress/bills/${id}/changes`}
									>
										See all{' '}
										{plural(sections.length, 'section')}
									</Link>
								}
								title='Most changed sections'
							/>
							{most.map((section) => (
								<Box
									key={section.usc_section_id}
									sx={{ py: 1.5, borderTop: line }}
								>
									<Box
										sx={{
											display: 'flex',
											justifyContent: 'space-between',
											gap: 1.5,
										}}
									>
										<span>
											<strong>
												{Number.parseInt(
													section.usc_chapter
														.short_title ?? '',
													10,
												)}{' '}
												U.S.C.{' '}
												{section.usc_section.number}
											</strong>{' '}
											{section.usc_section.heading}
										</span>
										<strong>{section.changes}</strong>
									</Box>
									<Box
										aria-hidden
										sx={{
											mt: 0.75,
											height: 8,
											width: `${(100 * section.changes) / (most[0]?.changes ?? 1)}%`,
											bgcolor: colors.gold,
										}}
									/>
								</Box>
							))}
						</Box>
					)}

					{data.legislation_vote.length > 0 && (
						<Box sx={{ mb: 4 }}>
							<SectionHeading title='Votes' />
							{data.legislation_vote.map((vote) => {
								const tally = (value: unknown) => {
									const parsed = JSON.parse(
										(value as string | null) ?? '{}',
									) as { yay?: number; nay?: number };
									return {
										yea: parsed.yay ?? 0,
										nay: parsed.nay ?? 0,
									};
								};
								const total = tally(vote.total);
								return (
									<Box
										key={vote.id}
										sx={{ py: 1.5, borderTop: line }}
									>
										<Typography
											sx={{
												fontWeight: 800,
												mb: 0.75,
												color: vote.passed
													? colors.passed
													: colors.failed,
											}}
										>
											{vote.chamber}{' '}
											{vote.passed ? 'passed' : 'failed'}{' '}
											{total.yea}–{total.nay}
										</Typography>
										<VoteBar
											democrat={tally(vote.democrat)}
											independent={tally(
												vote.independent,
											)}
											republican={tally(vote.republican)}
										/>
										<Typography
											color='textSecondary'
											variant='caption'
										>
											{day(vote.datetime)},{' '}
											{vote.question}
										</Typography>
									</Box>
								);
							})}
						</Box>
					)}
				</Box>

				<Box sx={{ minWidth: 0 }}>
					<SectionHeading title='History' />
					<Box
						component='ol'
						sx={{ listStyle: 'none', m: 0, mb: 4, p: 0 }}
					>
						{history.map((item) => (
							<Box
								component='li'
								key={item.key}
								sx={{
									display: 'flex',
									gap: 2,
									py: 1,
									borderTop: line,
								}}
							>
								<Typography
									color='textSecondary'
									sx={{ flex: '0 0 84px' }}
									variant='body2'
								>
									{day(item.date)}
								</Typography>
								<Typography variant='body2'>
									{item.text}
								</Typography>
							</Box>
						))}
					</Box>

					<SectionHeading title='Co-sponsors' />
					<Box sx={{ mb: 4 }}>
						{cosponsors.length ? (
							cosponsors.slice(0, 5).map((sponsor) => (
								<Box
									key={sponsor.legislator?.bioguide_id}
									sx={{ py: 0.75, borderTop: line }}
								>
									<Link
										href={`/congress/legislators/${sponsor.legislator?.bioguide_id}`}
									>
										{sponsor.legislator?.first_name}{' '}
										{sponsor.legislator?.last_name}
									</Link>{' '}
									<PartyTag
										party={sponsor.legislator?.party}
									/>
								</Box>
							))
						) : (
							<Typography>None</Typography>
						)}
						{cosponsors.length > 5 && (
							<Typography color='textSecondary' variant='body2'>
								and {cosponsors.length - 5} more
							</Typography>
						)}
					</Box>

					{[
						['Policy areas', areas],
						['Tags', tags],
					].map(([heading, items]) =>
						(items as string[]).length ? (
							<Box key={heading as string} sx={{ mb: 3 }}>
								<SectionHeading title={heading as string} />
								<Box
									sx={{
										display: 'flex',
										flexWrap: 'wrap',
										gap: 1,
									}}
								>
									{(items as string[]).map((item) => (
										<Chip key={item} label={item} />
									))}
								</Box>
							</Box>
						) : null,
					)}
				</Box>
			</Box>
		</HydrateClient>
	);
}

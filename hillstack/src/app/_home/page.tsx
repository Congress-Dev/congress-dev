import { Box, Button, Typography } from '@mui/material';
import Link from 'next/link';
import { RecentBills } from '~/app/_home/recentBills';
import { RecentVotes } from '~/app/_home/recentVotes';
import { HomeSearch } from '~/app/_home/search';
import { SignedIn } from '~/app/_home/signedIn';
import {
	CodeShelf,
	type LitTitle,
	PageContainer,
	SectionHeading,
} from '~/components/ui';
import { colors } from '~/theme/tokens';
import { api } from '~/trpc/server';
import { getUSCodeComparePath } from '~/utils/uscode';

const day = (date: Date | null | undefined) =>
	date?.toLocaleDateString('en-US', {
		month: 'long',
		day: 'numeric',
		year: 'numeric',
		timeZone: 'UTC',
	});

/** The names of titles are stored in capitals */
const titleCase = (name: string) =>
	name
		.toLowerCase()
		.replace(/(?!^)\b(and|of|the)\b|\b\w/g, (word, small) =>
			small ? word : word.toUpperCase(),
		);

export async function HomePage() {
	const [{ pair, changes }, bills, votes] = await Promise.all([
		api.uscode.compare({}),
		api.home.recentBills(),
		api.home.recentVotes(),
	]);

	// Changes of only notes don't change the law
	const changed = changes.filter((change) => change.change !== 'notes');
	const titles = new Map<number, { name: string; count: number }>();
	for (const change of changed) {
		const number = Number.parseInt(change.short_title, 10);
		const title = titles.get(number) ?? {
			name: change.long_title ?? '',
			count: 0,
		};
		title.count += 1;
		titles.set(number, title);
	}
	const releases = pair
		? { from: pair.from.slug, to: pair.to.slug }
		: undefined;
	const lit = new Map<number, LitTitle>(
		[...titles].map(([number, title]) => [
			number,
			{
				count: title.count,
				label: `Title ${number}, ${title.name}: ${title.count} sections changed`,
				href: releases && getUSCodeComparePath(releases),
			},
		]),
	);
	const dates = pair && {
		from: day(pair.from.effective_date),
		to: day(pair.to.effective_date),
	};

	return (
		<>
			<Box sx={{ bgcolor: colors.band, pt: 6 }}>
				<PageContainer>
					<Typography
						sx={{
							maxWidth: 860,
							fontSize: 'clamp(2rem, 5.4vw, 3.5rem)',
						}}
						variant='h1'
					>
						{changed.length
							? `${changed.length} ${changed.length === 1 ? 'section' : 'sections'} of federal law changed in the latest release`
							: 'What Congress is doing to federal law'}
					</Typography>
					<Typography
						sx={{
							mt: 2,
							mb: 3,
							maxWidth: 680,
							fontSize: '1.125rem',
						}}
					>
						{dates?.from && dates.to
							? `The US Code is 54 titles. The gold ones changed between the releases of ${dates.from} and ${dates.to}.`
							: 'Follow bills and see what they would change in the US Code.'}
					</Typography>
					<HomeSearch />
					<Box sx={{ pt: 4 }}>
						<CodeShelf lit={lit} />
					</Box>
				</PageContainer>
			</Box>

			<SignedIn />

			<PageContainer sx={{ pt: 6 }}>
				<SectionHeading
					action={<Link href='/congress/bills'>All bills</Link>}
					title='Bills that just moved'
				/>
				<RecentBills bills={bills} />
			</PageContainer>

			<PageContainer sx={{ py: 6 }}>
				<Box
					sx={{
						display: 'grid',
						gap: 6,
						gridTemplateColumns: { xs: '1fr', md: '4fr 3fr' },
					}}
				>
					<Box sx={{ minWidth: 0 }}>
						<SectionHeading title='Latest votes' />
						<RecentVotes votes={votes} />
					</Box>
					<Box sx={{ minWidth: 0 }}>
						<SectionHeading title='What changed in the law' />
						{[...titles].map(([number, title]) => (
							<Box
								key={number}
								sx={{
									display: 'flex',
									gap: 2,
									py: 2,
									borderTop: `1px solid ${colors.line}`,
								}}
							>
								<Typography
									component='span'
									sx={{
										flex: 'none',
										width: 46,
										height: 58,
										pt: 1.75,
										textAlign: 'center',
										bgcolor: colors.gold,
										color: colors.ink,
									}}
									variant='h2'
								>
									{number}
								</Typography>
								<Box>
									<Typography sx={{ fontWeight: 800 }}>
										{titleCase(title.name)}
									</Typography>
									<Typography
										color='textSecondary'
										variant='body2'
									>
										{title.count}{' '}
										{title.count === 1
											? 'section'
											: 'sections'}{' '}
										changed
									</Typography>
								</Box>
							</Box>
						))}
						{releases && (
							<Link href={getUSCodeComparePath(releases)}>
								Compare the two releases
							</Link>
						)}
					</Box>
				</Box>
			</PageContainer>

			<Box sx={{ bgcolor: colors.gold, color: colors.ink, py: 4 }}>
				<PageContainer>
					<Box
						sx={{
							display: 'flex',
							flexWrap: 'wrap',
							justifyContent: 'space-between',
							alignItems: 'center',
							gap: 2.5,
						}}
					>
						<Box>
							<Typography variant='h2'>
								Watch a section of the law
							</Typography>
							<Typography sx={{ mt: 0.5 }}>
								Sign in, pick one such as 42 U.S.C. 1395ww, and
								see every bill that would change it.
							</Typography>
						</Box>
						<Button
							color='secondary'
							component={Link}
							href='/user/tracking'
							size='large'
							variant='contained'
						>
							Start tracking
						</Button>
					</Box>
				</PageContainer>
			</Box>
		</>
	);
}

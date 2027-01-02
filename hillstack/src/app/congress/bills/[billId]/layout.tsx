import { Box, Typography } from '@mui/material';
import type { Params } from 'next/dist/server/request/params';
import Link from 'next/link';
import { InterestBadge } from '~/app/congress/bills/[billId]/interestBadge';
import { LegislationFollow } from '~/app/congress/bills/[billId]/overview/follow';
import {
	LawTag,
	NavTabs,
	PageBand,
	PageContainer,
	PartyTag,
} from '~/components/ui';
import { BillVersionEnum } from '~/enums';
import { colors } from '~/theme/tokens';
import { api, HydrateClient } from '~/trpc/server';
import { formatBillNumber, getMilestones } from '~/utils/billStatus';

const day = (date: Date | null) =>
	date?.toLocaleDateString('en-US', {
		month: 'short',
		day: 'numeric',
		year: 'numeric',
		timeZone: 'UTC',
	});

export default async function BillLayout({
	params,
	children,
}: {
	params: Promise<Params>;
	children: React.ReactNode;
}) {
	const { billId } = await params;
	const id = Number(billId as string);
	const data = await api.bill.get({ id });

	const latestVersion =
		data.legislation_version[data.legislation_version.length - 1];
	const sponsor = data.legislation_sponsorship.find(
		(sponsor) => !sponsor.cosponsor,
	)?.legislator;
	// This page has only some of the actions, so the date of introduction is known from
	// the text as introduced, or not at all
	const introduced = data.legislation_version.find(
		(version) =>
			version.legislation_version === 'IH' ||
			version.legislation_version === 'IS',
	)?.effective_date;
	const milestones = getMilestones(
		data.legislation_action,
		data.legislation_version,
	).map((milestone) =>
		milestone.stage === 0
			? { ...milestone, date: introduced ?? null }
			: milestone,
	);
	const base = `/congress/bills/${id}`;
	const amendments = data._count.legislation_amendment;

	return (
		<HydrateClient>
			<PageBand
				actions={<LegislationFollow legislation_id={id} />}
				eyebrow={
					<>
						{data.signed ? (
							<LawTag
								label={data.signed.text?.replace(/\.$/, '')}
							/>
						) : (
							<Box component='span' sx={{ fontWeight: 700 }}>
								{latestVersion?.legislation_version
									? BillVersionEnum[
											latestVersion.legislation_version
										]
									: 'Unknown status'}
							</Box>
						)}
						<span>
							{formatBillNumber(data)}
							{data.congress &&
								`, ${data.congress.session_number}th Congress`}
						</span>
						<InterestBadge legislationId={id} />
					</>
				}
				title={data.title}
			>
				{sponsor && (
					<Box
						sx={{
							display: 'flex',
							flexWrap: 'wrap',
							alignItems: 'center',
							gap: 1,
						}}
					>
						<Typography component='span'>
							Sponsored by{' '}
							<Link
								href={`/congress/legislators/${sponsor.bioguide_id}`}
							>
								{sponsor.first_name} {sponsor.last_name}
							</Link>
						</Typography>
						<PartyTag
							label={
								sponsor.state
									? `${sponsor.party}, ${sponsor.state}`
									: undefined
							}
							party={sponsor.party}
						/>
					</Box>
				)}
				<Box
					aria-label='Progress'
					component='ol'
					sx={{
						display: 'flex',
						flexWrap: 'wrap',
						gap: '12px 6px',
						listStyle: 'none',
						m: 0,
						mt: 3,
						mb: 1.5,
						p: 0,
					}}
				>
					{milestones.map((milestone, index) => (
						<Box
							component='li'
							key={`${milestone.label}-${index}`}
							sx={{
								flex: '1 1 140px',
								borderTop: `6px solid ${milestone.label === 'Became law' ? colors.law : colors.blue}`,
								pt: 1,
							}}
						>
							<Typography
								sx={{ fontWeight: 800, lineHeight: 1.3 }}
								variant='body2'
							>
								{milestone.label}
							</Typography>
							<Typography color='textSecondary' variant='body2'>
								{day(milestone.date)}
							</Typography>
						</Box>
					))}
				</Box>
				<NavTabs
					label='Bill'
					tabs={[
						{ href: `${base}/overview`, label: 'Overview' },
						{ href: `${base}/text`, label: 'Text' },
						{ href: `${base}/changes`, label: 'Changes' },
						{ href: `${base}/spending`, label: 'Spending' },
						{ href: `${base}/debates`, label: 'Debates' },
						{
							href: `${base}/amendments`,
							label: amendments
								? `Amendments (${amendments.toLocaleString('en-US')})`
								: 'Amendments',
						},
					]}
				/>
			</PageBand>
			<PageContainer sx={{ py: 4 }}>{children}</PageContainer>
		</HydrateClient>
	);
}

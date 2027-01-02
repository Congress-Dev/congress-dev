import { Box, Paper, Typography } from '@mui/material';
import Link from 'next/link';
import { PartyTag, partyKey, StageMeter } from '~/components/ui';
import { colors } from '~/theme/tokens';
import type { RouterOutputs } from '~/trpc/react';
import { formatBillNumber, getMilestones } from '~/utils/billStatus';

type Bill = RouterOutputs['home']['recentBills'][number];

export function formatDay(date: Date | null | undefined) {
	return (
		date?.toLocaleDateString('en-US', {
			month: 'short',
			day: 'numeric',
			timeZone: 'UTC',
		}) ?? ''
	);
}

function describeChanges(changes: Bill['changes']) {
	if (!changes) return 'No changes to the US Code found';
	const { sections, titles } = changes;
	const where =
		titles.length === 1 ? `Title ${titles[0]}` : `${titles.length} titles`;
	return `Changes ${sections} ${sections === 1 ? 'section' : 'sections'} of ${where}`;
}

export function RecentBills({ bills }: { bills: Bill[] }) {
	return (
		<Box
			sx={{
				display: 'grid',
				gap: 2,
				gridTemplateColumns: {
					xs: '1fr',
					sm: '1fr 1fr',
					lg: 'repeat(4, 1fr)',
				},
			}}
		>
			{bills.map((bill) => {
				const milestones = getMilestones(
					bill.legislation_action,
					bill.legislation_version,
				);
				const latest = milestones.reduce((best, next) =>
					next.stage >= best.stage ? next : best,
				);
				const sponsor = bill.sponsor;
				return (
					<Paper
						component='article'
						key={bill.legislation_id}
						sx={{
							display: 'flex',
							flexDirection: 'column',
							gap: 1.25,
							p: 2.5,
							bgcolor: colors.surface,
						}}
					>
						<Box
							sx={{
								display: 'flex',
								justifyContent: 'space-between',
								gap: 1,
							}}
						>
							<Typography
								sx={{ fontWeight: 700, color: colors.muted }}
								variant='body2'
							>
								{formatBillNumber(bill)}
							</Typography>
							{sponsor && (
								<PartyTag
									label={[
										partyKey(sponsor.party),
										sponsor.state,
									]
										.filter(Boolean)
										.join('-')}
									party={sponsor.party}
								/>
							)}
						</Box>
						<Typography
							component='h3'
							sx={{
								display: '-webkit-box',
								WebkitBoxOrient: 'vertical',
								WebkitLineClamp: 4,
								overflow: 'hidden',
							}}
							title={bill.title ?? undefined}
							variant='h3'
						>
							<Link
								href={`/congress/bills/${bill.legislation_id}/overview`}
							>
								{bill.title}
							</Link>
						</Typography>
						{sponsor && (
							<Typography color='textSecondary' variant='body2'>
								{sponsor.first_name} {sponsor.last_name}
							</Typography>
						)}
						<Box sx={{ mt: 'auto', pt: 1 }}>
							<StageMeter
								label={`${latest.stage === 3 ? 'Passed both' : latest.label}${latest.date ? `, ${formatDay(latest.date)}` : ''}`}
								stage={latest.stage}
							/>
						</Box>
						<Typography variant='body2'>
							{describeChanges(bill.changes)}
						</Typography>
					</Paper>
				);
			})}
		</Box>
	);
}

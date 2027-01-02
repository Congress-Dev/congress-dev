import { Box, Typography } from '@mui/material';
import Link from 'next/link';
import { formatDay } from '~/app/_home/recentBills';
import { VoteBar } from '~/components/ui';
import { colors } from '~/theme/tokens';
import type { RouterOutputs } from '~/trpc/react';
import { formatBillNumber } from '~/utils/billStatus';

type Vote = RouterOutputs['home']['recentVotes'][number];

export function RecentVotes({ votes }: { votes: Vote[] }) {
	return (
		<>
			{votes.map((vote) => (
				<Box
					component='article'
					key={vote.id}
					sx={{ py: 2, borderTop: `1px solid ${colors.line}` }}
				>
					<Box
						sx={{
							display: 'flex',
							flexWrap: 'wrap',
							justifyContent: 'space-between',
							gap: 1,
							mb: 1,
						}}
					>
						{vote.legislation && (
							<Typography sx={{ fontWeight: 700, minWidth: 0 }}>
								<Link
									href={`/congress/bills/${vote.legislation.legislation_id}/overview`}
								>
									{formatBillNumber(vote.legislation)}
								</Link>{' '}
								{vote.legislation.title}
							</Typography>
						)}
						<Typography
							sx={{
								fontWeight: 800,
								color: vote.passed
									? colors.passed
									: colors.failed,
							}}
						>
							{vote.passed ? 'Passed' : 'Failed'} {vote.total.yea}
							–{vote.total.nay}
						</Typography>
					</Box>
					<VoteBar {...vote} />
					<Typography color='textSecondary' variant='caption'>
						{vote.chamber}, {formatDay(vote.datetime)}. Yes:{' '}
						{vote.republican.yea} R, {vote.democrat.yea} D. No:{' '}
						{vote.republican.nay} R, {vote.democrat.nay} D.
					</Typography>
				</Box>
			))}
		</>
	);
}

import { Box, Button, Link as MuiLink, Paper, Typography } from '@mui/material';
import Link from 'next/link';
import { colors } from '~/theme/tokens';
import { BILL_STAGES, LAW_STAGE } from '~/utils/billStatus';
import {
	type Bill,
	describeRecord,
	formatDay,
	getRecordPath,
	getStatusText,
	hasEnded,
} from './utils';

function BoardCard({ bill }: { bill: Bill }) {
	// The latest debate says more than a later mention
	const entry = bill.record.find((x) => x.debated) ?? bill.record[0];
	return (
		<Paper
			sx={{
				p: 1.5,
				mb: 1,
				borderTop: `4px solid ${bill.stage === LAW_STAGE ? colors.law : colors.blue}`,
				opacity: hasEnded(bill) ? 0.7 : 1,
			}}
		>
			<MuiLink
				component={Link}
				href={`/congress/bills/${bill.id}/overview`}
				sx={{ fontWeight: 'bold' }}
				underline='hover'
			>
				{bill.number}
			</MuiLink>
			<Typography sx={{ overflowWrap: 'anywhere' }}>
				{bill.title}
			</Typography>
			<Typography color='textSecondary' sx={{ fontSize: 13 }}>
				{`${getStatusText(bill)}, ${formatDay(bill.status.date)}`}
			</Typography>
			{entry && (
				<MuiLink
					component={Link}
					href={getRecordPath(entry)}
					sx={{ fontSize: 13 }}
					underline='hover'
				>
					{`${describeRecord(entry)}, ${formatDay(entry.date)}`}
				</MuiLink>
			)}
		</Paper>
	);
}

/** The followed bills in a column for each stage */
export function BillBoard({ bills }: { bills: Bill[] }) {
	if (bills.length === 0) {
		return (
			<Box sx={{ textAlign: 'center', py: 8 }}>
				<Typography sx={{ mb: 2 }}>
					You don't follow any bills yet. Use the follow button on a
					bill to see it here.
				</Typography>
				<Button
					component={Link}
					href='/congress/bills'
					variant='outlined'
				>
					Search bills
				</Button>
			</Box>
		);
	}

	return (
		<Box sx={{ overflowX: 'auto' }}>
			<Box
				sx={{
					display: 'grid',
					gridTemplateColumns: `repeat(${BILL_STAGES.length}, minmax(200px, 1fr))`,
					gap: 2,
				}}
			>
				{BILL_STAGES.map((stage, index) => {
					const inStage = bills.filter(
						(bill) => bill.stage === index,
					);
					return (
						<Box component='section' key={stage}>
							<Typography
								component='h2'
								sx={{ mb: 1.5 }}
								variant='h4'
							>
								{`${stage} (${inStage.length})`}
							</Typography>
							{inStage.map((bill) => (
								<BoardCard bill={bill} key={bill.id} />
							))}
						</Box>
					);
				})}
			</Box>
		</Box>
	);
}

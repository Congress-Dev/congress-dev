import { Box, Typography } from '@mui/material';
import type { inferRouterOutputs } from '@trpc/server';
import Link from 'next/link';
import { PartyTag, ShelfStrip, StageMeter } from '~/components/ui';
import type { AppRouter } from '~/server/api/root';
import { colors } from '~/theme/tokens';
import { BILL_STAGES, formatBillNumber, LAW_STAGE } from '~/utils/billStatus';

export interface BillSearchResultProps {
	bill: inferRouterOutputs<AppRouter>['bill']['search']['legislation'][0];
}

export const BILL_COLUMNS = [
	{ label: 'Bill', width: '34%' },
	{ label: 'Sponsor', width: '16%' },
	{ label: 'Status', width: '16%' },
	{ label: 'Last moved', width: '13%' },
	{ label: 'Changes to the US Code', width: '21%' },
];

function statusLabel(status: BillSearchResultProps['bill']['status']) {
	if (status.stage === LAW_STAGE) return 'Became law';
	if (status.vetoed) return 'Vetoed';
	if (status.stage === 3) return 'Passed both';
	if (status.stage === 2) {
		return status.passed_house ? 'Passed House' : 'Passed Senate';
	}
	return BILL_STAGES[status.stage];
}

export function BillSearchResult({ bill }: BillSearchResultProps) {
	const legislator = bill.legislation_sponsorship[0]?.legislator;
	const changes = bill.changes;

	return (
		<tr>
			<td>
				<Typography
					sx={{ fontWeight: 700, color: colors.muted }}
					variant='body2'
				>
					{formatBillNumber(bill)}, {bill.congress?.session_number}th
					Congress
				</Typography>
				<Typography component='div' variant='h4'>
					<Link href={`/congress/bills/${bill.legislation_id}`}>
						{bill.title}
					</Link>
				</Typography>
			</td>
			<td>
				{legislator && (
					<>
						<Box sx={{ mb: 0.5 }}>
							{legislator.first_name} {legislator.last_name}
						</Box>
						<PartyTag party={legislator.party} />
					</>
				)}
			</td>
			<td>
				<StageMeter
					label={statusLabel(bill.status)}
					stage={bill.status.stage}
				/>
			</td>
			<td>
				{/* The column has no header when the row is stacked */}
				<Box
					component='span'
					sx={{ '@media (min-width: 761px)': { display: 'none' } }}
				>
					Last moved{' '}
				</Box>
				{bill.status.last_moved?.toLocaleDateString('en-US', {
					month: 'short',
					day: 'numeric',
					year: 'numeric',
					timeZone: 'UTC',
				}) ?? 'Unknown'}
			</td>
			<td>
				{changes ? (
					<>
						<ShelfStrip titles={changes.titles} />
						<Typography sx={{ fontWeight: 700 }} variant='body2'>
							{changes.titles.length === 1
								? `Title ${changes.titles[0]}`
								: `${changes.titles.length} titles`}
							, {changes.sections}{' '}
							{changes.sections === 1 ? 'section' : 'sections'}
						</Typography>
					</>
				) : (
					<Typography color='textSecondary' variant='body2'>
						None found
					</Typography>
				)}
			</td>
		</tr>
	);
}

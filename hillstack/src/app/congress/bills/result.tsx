import { Box, Typography } from '@mui/material';
import type { inferRouterOutputs } from '@trpc/server';
import Link from 'next/link';
import { PartyTag, ShelfStrip, StageMeter } from '~/components/ui';
import type { AppRouter } from '~/server/api/root';
import { colors } from '~/theme/tokens';
import { formatBillNumber, getMilestones, LAW_STAGE } from '~/utils/billStatus';

export interface BillSearchResultProps {
	bill: inferRouterOutputs<AppRouter>['bill']['search']['legislation'][0];
}

export const BILL_COLUMNS = [
	{ label: 'Bill', width: '40%' },
	{ label: 'Sponsor', width: '19%' },
	{ label: 'Status', width: '19%' },
	{ label: 'Changes to the US Code', width: '22%' },
];

export function BillSearchResult({ bill }: BillSearchResultProps) {
	const legislator = bill.legislation_sponsorship[0]?.legislator;
	const milestones = getMilestones([], bill.legislation_version);
	const latest = bill.signed
		? { stage: LAW_STAGE, label: 'Became law' }
		: milestones.reduce((best, next) =>
				next.stage >= best.stage ? next : best,
			);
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
					label={latest.stage === 3 ? 'Passed both' : latest.label}
					stage={latest.stage}
				/>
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

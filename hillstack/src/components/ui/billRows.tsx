import { Box, Typography } from '@mui/material';
import Link from 'next/link';
import { colors } from '~/theme/tokens';
import { formatBillNumber } from '~/utils/billStatus';

export interface BillRow {
	legislation_id: number;
	title: string | null;
	number: number | null;
	chamber: string | null;
	legislation_type: string | null;
	congress: { session_number: number | null } | null;
}

/** A short list of bills, such as those that a legislator sponsored */
export function BillRows({ bills }: { bills: BillRow[] }) {
	if (!bills.length) return <Typography>No bills found.</Typography>;
	return (
		<Box component='ul' sx={{ listStyle: 'none', m: 0, p: 0 }}>
			{bills.map((bill) => (
				<Box
					component='li'
					key={bill.legislation_id}
					sx={{ py: 1.5, borderTop: `1px solid ${colors.line}` }}
				>
					<Typography
						sx={{ fontWeight: 700, color: colors.muted }}
						variant='body2'
					>
						{formatBillNumber(bill)}
						{bill.congress &&
							`, ${bill.congress.session_number}th Congress`}
					</Typography>
					<Link href={`/congress/bills/${bill.legislation_id}`}>
						{bill.title}
					</Link>
				</Box>
			))}
		</Box>
	);
}

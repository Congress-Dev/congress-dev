import { Typography } from '@mui/material';
import Link from 'next/link';
import { PageBand, PageContainer } from '~/components/ui';

export default function NotFound() {
	return (
		<>
			<PageBand title='Page not found' />
			<PageContainer sx={{ py: 4 }}>
				<Typography>
					There is nothing at this address.{' '}
					<Link href='/'>Go home</Link> or{' '}
					<Link href='/congress/bills'>search the bills</Link>.
				</Typography>
			</PageContainer>
		</>
	);
}

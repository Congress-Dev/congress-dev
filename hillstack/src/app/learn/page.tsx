import { Typography } from '@mui/material';
import { PageBand, PageContainer } from '~/components/ui';

export default function Learn() {
	return (
		<>
			<PageBand
				description='Your guide to U.S. lawmaking.'
				title='Knowledge Base'
			/>
			<PageContainer sx={{ py: 4 }}>
				<Typography>There are no articles here yet.</Typography>
			</PageContainer>
		</>
	);
}

'use client';

import { Button, Typography } from '@mui/material';
import { signIn } from 'next-auth/react';
import { PageBand, PageContainer } from './page';

/** In place of a page that is about the person's own things */
export function SignInPrompt({
	title,
	children,
}: {
	title: string;
	children: React.ReactNode;
}) {
	return (
		<>
			<PageBand title={title} />
			<PageContainer sx={{ py: 4 }}>
				<Typography sx={{ mb: 2, maxWidth: 560 }}>
					{children}
				</Typography>
				<Button
					onClick={() => signIn('google', { redirect: false })}
					variant='contained'
				>
					Sign in
				</Button>
			</PageContainer>
		</>
	);
}

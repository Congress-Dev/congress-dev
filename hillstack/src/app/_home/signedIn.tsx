'use client';

import { useSession } from 'next-auth/react';
import { Dashboard } from '~/app/_home/dashboard';
import { PageContainer, SectionHeading } from '~/components/ui';

/** What someone follows, once signed in */
export function SignedIn() {
	const { data: session } = useSession();
	if (!session) return null;
	return (
		<PageContainer sx={{ pt: 5 }}>
			<SectionHeading title='What you follow' />
			<Dashboard />
		</PageContainer>
	);
}

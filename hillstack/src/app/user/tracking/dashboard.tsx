'use client';

import {
	Alert,
	Box,
	Button,
	CircularProgress,
	Container,
	Tab,
	Tabs,
	Typography,
} from '@mui/material';
import Link from 'next/link';
import { useRouter, useSearchParams } from 'next/navigation';
import { useSession } from 'next-auth/react';
import { useState } from 'react';
import { api } from '~/trpc/react';
import { ActivityFeed } from './activityFeed';
import { AddSection } from './addSection';
import { BillBoard } from './billBoard';
import { SectionBills } from './sectionBills';
import { useLastVisit } from './useLastVisit';
import { formatDay } from './utils';

const TABS = [
	{ value: 'sections', label: 'By section' },
	{ value: 'activity', label: 'Activity' },
	{ value: 'bills', label: 'My bills' },
];

function Loading() {
	return (
		<Box sx={{ display: 'flex', justifyContent: 'center', py: 8 }}>
			<CircularProgress />
		</Box>
	);
}

export function TrackingDashboard() {
	const { data: session, status } = useSession();
	const router = useRouter();
	const params = useSearchParams();
	const [adding, setAdding] = useState(false);
	const lastVisit = useLastVisit();

	const tab =
		TABS.find((x) => x.value === params.get('tab'))?.value ?? 'sections';
	const enabled = Boolean(session);
	const tracked = api.tracking.sections.useQuery(undefined, {
		enabled: enabled && tab !== 'bills',
	});
	const followed = api.tracking.followedBills.useQuery(undefined, {
		enabled: enabled && tab === 'bills',
	});
	const query = tab === 'bills' ? followed : tracked;

	if (status === 'loading') return <Loading />;

	if (!session) {
		return (
			<Container maxWidth='md' sx={{ py: 4 }}>
				<Alert severity='info'>
					Please log in to track sections of the US Code.
				</Alert>
			</Container>
		);
	}

	const isNew = (day: string | null) =>
		Boolean(lastVisit && day && day >= lastVisit);
	const moved = (
		query.data && 'bills' in query.data ? query.data.bills : []
	).filter((bill) => isNew(bill.latestDate)).length;

	return (
		<Container maxWidth='xl' sx={{ py: 3 }}>
			<Box
				sx={{
					display: 'flex',
					flexWrap: 'wrap',
					alignItems: 'center',
					justifyContent: 'space-between',
					gap: 2,
				}}
			>
				<Box>
					<Typography component='h1' variant='h1'>
						Tracking
					</Typography>
					<Typography
						color='textSecondary'
						sx={{ mt: 1 }}
						variant='body2'
					>
						{moved > 0 && lastVisit
							? `${moved} ${moved === 1 ? 'bill has' : 'bills have'} moved since ${formatDay(lastVisit)}.`
							: 'The parts of the US Code you track, and the bills that would change them.'}
					</Typography>
				</Box>
				<Button onClick={() => setAdding(true)} variant='contained'>
					Add section
				</Button>
			</Box>

			<Tabs
				aria-label='Views'
				onChange={(_, value) =>
					router.replace(`/user/tracking?tab=${value}`, {
						scroll: false,
					})
				}
				sx={{ borderBottom: 1, borderColor: 'divider', mt: 2, mb: 3 }}
				value={tab}
			>
				{TABS.map((x) => (
					<Tab key={x.value} label={x.label} value={x.value} />
				))}
			</Tabs>

			{query.isLoading && <Loading />}
			{query.isError && (
				<Alert severity='error'>
					This could not be loaded. Please try again.
				</Alert>
			)}

			{tab === 'bills' && followed.data && (
				<BillBoard bills={followed.data} />
			)}

			{tab !== 'bills' && tracked.data?.sections.length === 0 && (
				<Box sx={{ textAlign: 'center', py: 8 }}>
					<Typography sx={{ mb: 2 }}>
						You don't track any sections yet. Add one by its
						citation, or describe what you care about to find some.
					</Typography>
					<Button
						component={Link}
						href='/user/interests'
						variant='outlined'
					>
						Find sections by interest
					</Button>
				</Box>
			)}
			{tab === 'sections' &&
				tracked.data &&
				tracked.data.sections.length > 0 && (
					<SectionBills data={tracked.data} isNew={isNew} />
				)}
			{tab === 'activity' &&
				tracked.data &&
				tracked.data.sections.length > 0 && (
					<ActivityFeed bills={tracked.data.bills} />
				)}

			<AddSection onClose={() => setAdding(false)} open={adding} />
		</Container>
	);
}

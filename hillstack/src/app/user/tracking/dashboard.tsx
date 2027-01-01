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
import { useMemo, useState } from 'react';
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
] as const;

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
		enabled,
	});
	// The activity is of the followed bills too, not just the ones of tracked sections
	const activity = useMemo(() => {
		if (!tracked.data || !followed.data) return undefined;
		const ids = new Set(tracked.data.bills.map((bill) => bill.id));
		return [
			...tracked.data.bills,
			...followed.data
				.filter((bill) => !ids.has(bill.id))
				.map((bill) => ({ ...bill, sections: [] })),
		];
	}, [tracked.data, followed.data]);
	const queries = {
		sections: [tracked],
		activity: [tracked, followed],
		bills: [followed],
	}[tab];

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
	const onTab = {
		sections: tracked.data?.bills,
		activity,
		bills: followed.data,
	}[tab];
	const moved = onTab?.filter((bill) => isNew(bill.latestDate)).length ?? 0;
	const noSections = tracked.data?.sections.length === 0;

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

			{queries.some((x) => x.isLoading) && <Loading />}
			{queries.some((x) => x.isError) && (
				<Alert severity='error'>
					This could not be loaded. Please try again.
				</Alert>
			)}

			{tab === 'bills' && followed.data && (
				<BillBoard bills={followed.data} />
			)}

			{(tab === 'sections'
				? noSections
				: tab === 'activity' &&
					noSections &&
					activity?.length === 0) && (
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
					{Boolean(followed.data?.length) && (
						<Button
							component={Link}
							href='/user/tracking?tab=bills'
							sx={{ ml: 2 }}
						>
							See the bills you follow
						</Button>
					)}
				</Box>
			)}
			{tab === 'sections' &&
				tracked.data &&
				tracked.data.sections.length > 0 && (
					<SectionBills data={tracked.data} isNew={isNew} />
				)}
			{tab === 'activity' &&
				activity &&
				(!noSections || activity.length > 0) && (
					<ActivityFeed bills={activity} />
				)}

			<AddSection onClose={() => setAdding(false)} open={adding} />
		</Container>
	);
}

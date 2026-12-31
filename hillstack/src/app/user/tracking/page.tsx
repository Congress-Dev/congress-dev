import type { Metadata } from 'next';
import { Suspense } from 'react';
import { TrackingDashboard } from './dashboard';

export const metadata: Metadata = { title: 'Tracking' };

export default function TrackingPage() {
	return (
		<Suspense>
			<TrackingDashboard />
		</Suspense>
	);
}

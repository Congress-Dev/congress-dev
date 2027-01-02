'use client';

import { Tab, Tabs } from '@mui/material';
import Link from 'next/link';
import { usePathname } from 'next/navigation';

/** The pages of one thing, such as a bill. Goes at the bottom of its PageBand. */
export function NavTabs({
	label,
	tabs,
}: {
	label: string;
	tabs: { href: string; label: string }[];
}) {
	const pathname = usePathname();
	return (
		<Tabs
			allowScrollButtonsMobile
			aria-label={label}
			scrollButtons={false}
			value={tabs.some((tab) => tab.href === pathname) ? pathname : false}
			variant='scrollable'
		>
			{tabs.map((tab) => (
				<Tab
					component={Link}
					href={tab.href}
					key={tab.href}
					label={tab.label}
					sx={{ px: 0, mr: 3.5 }}
					value={tab.href}
				/>
			))}
		</Tabs>
	);
}

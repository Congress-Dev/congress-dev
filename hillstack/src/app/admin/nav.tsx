'use client';

import { Tab, Tabs } from '@mui/material';
import Link from 'next/link';
import { usePathname } from 'next/navigation';

const PAGES = [
	{ label: 'Status', href: '/admin' },
	{ label: 'AI', href: '/admin/ai' },
	{ label: 'Users', href: '/admin/users' },
];

export function AdminNav() {
	const pathname = usePathname();

	return (
		<Tabs
			aria-label='Admin pages'
			component='nav'
			sx={{ mb: 3, borderBottom: 1, borderColor: 'divider' }}
			value={pathname}
		>
			{PAGES.map(({ label, href }) => (
				<Tab
					component={Link}
					href={href}
					key={href}
					label={label}
					value={href}
				/>
			))}
		</Tabs>
	);
}

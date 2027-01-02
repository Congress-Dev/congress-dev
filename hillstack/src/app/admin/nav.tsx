import { NavTabs, PageBand } from '~/components/ui';

const PAGES = [
	{ label: 'Status', href: '/admin' },
	{ label: 'AI', href: '/admin/ai' },
	{ label: 'Users', href: '/admin/users' },
];

/** The header of an admin page */
export function AdminHeader({ title }: { title: string }) {
	return (
		<PageBand eyebrow='Admin' title={title}>
			<NavTabs label='Admin pages' tabs={PAGES} />
		</PageBand>
	);
}

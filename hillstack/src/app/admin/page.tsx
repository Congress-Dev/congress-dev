import { requireAdminPage } from '~/server/auth/admin';
import { Status } from './status';

export default async function AdminPage() {
	await requireAdminPage();

	return <Status />;
}

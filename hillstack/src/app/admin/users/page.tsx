import { requireAdminPage } from '~/server/auth/admin';
import { Users } from './users';

export default async function AdminUsersPage() {
	const session = await requireAdminPage();

	return <Users ownEmail={session.user.email?.toLowerCase() ?? ''} />;
}

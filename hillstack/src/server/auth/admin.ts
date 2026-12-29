import 'server-only';

import { notFound } from 'next/navigation';
import { auth } from '~/server/auth';

/**
 * Hides an admin page from everyone else. The data is guarded separately, by
 * adminProcedure on each call.
 */
export async function requireAdminPage() {
	const session = await auth();

	if (session?.user?.role !== 'admin' || session.user.blocked) {
		notFound();
	}

	return session;
}

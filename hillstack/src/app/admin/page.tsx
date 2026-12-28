import { notFound } from 'next/navigation';
import { auth } from '~/server/auth';
import { Status } from './status';

export default async function AdminPage() {
	const session = await auth();

	// The data is guarded by adminProcedure; this keeps the page itself hidden
	if (session?.user?.role !== 'admin') {
		notFound();
	}

	return <Status />;
}

import { requireAdminPage } from '~/server/auth/admin';
import { AiPlatform } from './platform';

export default async function AdminAiPage() {
	await requireAdminPage();

	return <AiPlatform />;
}

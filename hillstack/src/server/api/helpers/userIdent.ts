import type { PrismaClient } from 'generated/prisma/client';

/**
 * What users follow and track belongs to their row in user_ident, which only the main site
 * makes when they sign in. Call this before saving the first of it.
 */
export async function ensureUserIdent(
	db: PrismaClient,
	user: { email: string; name?: string | null },
) {
	const [first = '', ...rest] = (user.name ?? '').trim().split(/\s+/);
	await db.user_ident.createMany({
		data: {
			user_id: user.email,
			user_first_name: first,
			user_last_name: rest.join(' '),
		},
		skipDuplicates: true,
	});
}

import { PrismaAdapter } from '@auth/prisma-adapter';
import NextAuth, { type DefaultSession } from 'next-auth';
import type { GoogleProfile } from 'next-auth/providers/google';
import GoogleProvider from 'next-auth/providers/google';
import { cache } from 'react';
import { env } from '~/env';

import { db } from '~/server/db';

declare module 'next-auth' {
	interface Session {
		user: {
			id: string;
			role: string;
			blocked: boolean;
		} & DefaultSession['user'];
	}
}

async function isBlocked(email: string | null | undefined) {
	if (!email) return false;

	const block = await db.user_block.findUnique({
		where: { email: email.toLowerCase() },
	});

	return block !== null;
}

const {
	auth: uncachedAuth,
	handlers,
	signIn,
	signOut,
} = NextAuth({
	providers: [
		GoogleProvider({
			clientId: env.GOOGLE_CLIENT_ID,
			clientSecret: env.GOOGLE_CLIENT_SECRET,
		}),
	],
	adapter: PrismaAdapter(db),
	events: {
		async signIn({ user, account, profile, isNewUser }) {
			const googleProfile = profile as GoogleProfile;

			if (
				account?.provider === 'google' &&
				googleProfile?.picture &&
				isNewUser
			) {
				try {
					const res = await fetch(googleProfile.picture);
					const buffer = Buffer.from(await res.arrayBuffer());
					const base64 = `data:image/jpeg;base64,${buffer.toString('base64')}`;

					await db.user.update({
						where: { id: user.id },
						data: { image: base64 },
					});
				} catch (err) {
					console.error('Failed to cache avatar', err);
				}
			}
		},
	},
	callbacks: {
		signIn: async ({ user, profile }) =>
			!(await isBlocked(profile?.email ?? user.email)),
		session: async ({ session, user }) => {
			const blocked = await isBlocked(user.email);

			return {
				...session,
				user: {
					...session.user,
					id: user.id,
					// Sessions live in the database, so this is re-read on each request
					role: blocked
						? 'user'
						: ((user as { role?: string }).role ?? 'user'),
					blocked,
				},
			};
		},
	},
});

const auth = cache(uncachedAuth);

export { auth, handlers, signIn, signOut };

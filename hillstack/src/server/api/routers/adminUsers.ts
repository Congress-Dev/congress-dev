import { TRPCError } from '@trpc/server';
import { Prisma } from 'generated/prisma/client';
import { z } from 'zod';
import { adminProcedure, createTRPCRouter } from '~/server/api/trpc';
import type { db } from '~/server/db';

type Transaction = Parameters<Parameters<(typeof db)['$transaction']>[0]>[0];

const emailInput = z.string().min(3).max(320).toLowerCase();

type UserRow = {
	email: string;
	id: string | null;
	name: string | null;
	role: string;
	created_at: Date | null;
	last_sign_in: Date | null;
	signed_in: boolean;
	has_legacy: boolean;
	questions: number;
	blocked_at: Date | null;
	blocked_by: string | null;
	total: number;
};

/**
 * Makes changes to admins wait for each other, then checks that the caller still is one.
 * Otherwise two admins removing each other at the same moment would leave none.
 */
async function lockAdmins(tx: Transaction, callerId: string) {
	await tx.$queryRaw`
		SELECT id FROM authentication."user"
		WHERE role = 'admin' ORDER BY id FOR UPDATE`;
	const caller = await tx.$queryRaw<{ id: string }[]>`
		SELECT id FROM authentication."user" u
		WHERE id = ${callerId} AND role = 'admin' AND NOT EXISTS (
			SELECT 1 FROM authentication.user_block b
			WHERE b.email = lower(u.email))`;

	if (caller.length === 0) throw new TRPCError({ code: 'FORBIDDEN' });
}

/** Ends the sessions of an account on both sites */
async function endSessions(tx: Transaction, email: string) {
	await tx.$executeRaw`
		DELETE FROM authentication.session s USING authentication."user" u
		WHERE u.id = s.user_id AND lower(u.email) = ${email}`;
	await tx.$executeRaw`
		UPDATE sensitive.user_ident SET user_auth_cookie = NULL,
			user_auth_google = NULL, user_auth_expiration = NULL
		WHERE lower(user_id) = ${email}`;
}

function refuseSelf(callerEmail: string, email: string) {
	if (callerEmail.toLowerCase() === email) {
		throw new TRPCError({
			code: 'BAD_REQUEST',
			message: 'You cannot do this to your own account.',
		});
	}
}

export const adminUsersRouter = createTRPCRouter({
	// Accounts of both sites, joined by email. Tokens and cookies are never selected
	list: adminProcedure
		.input(
			z.object({
				page: z.number().int().min(0),
				pageSize: z.number().int().min(1).max(100),
				search: z.string().max(200),
			}),
		)
		.query(async ({ ctx, input }) => {
			const search = input.search.trim().toLowerCase();
			const where = search
				? Prisma.sql`WHERE position(${search} in a.email) > 0
					OR position(${search} in lower(a.name)) > 0`
				: Prisma.empty;

			const rows = await ctx.db.$queryRaw<UserRow[]>`
				WITH accounts AS (
					SELECT coalesce(lower(u.email), lower(i.user_id)) AS email,
						u.id,
						coalesce(u.name, concat_ws(' ', i.user_first_name,
							i.user_last_name)) AS name,
						coalesce(u.role, 'user') AS role,
						u.created_at,
						i.user_id AS legacy_id,
						i.user_image IS NOT NULL AS has_legacy,
						coalesce(i.user_auth_cookie IS NOT NULL
							AND i.user_auth_expiration > now()::timestamp, false)
							AS legacy_signed_in
					FROM authentication."user" u
					FULL JOIN sensitive.user_ident i
						ON lower(i.user_id) = lower(u.email)
				)
				SELECT a.email, a.id, a.name, a.role, a.created_at,
					s.last_sign_in,
					(coalesce(s.active, false) OR a.legacy_signed_in) AS signed_in,
					coalesce(a.has_legacy, false) AS has_legacy,
					(SELECT count(*)::int FROM sensitive.user_llm_query q
						WHERE q.user_id = a.legacy_id) AS questions,
					b.created_at AS blocked_at,
					b.created_by AS blocked_by,
					(count(*) OVER ())::int AS total
				FROM accounts a
				LEFT JOIN LATERAL (
					SELECT max(created_at) AS last_sign_in,
						bool_or(expires > now()) AS active
					FROM authentication.session WHERE user_id = a.id
				) s ON true
				LEFT JOIN authentication.user_block b ON b.email = a.email
				${where}
				ORDER BY a.role, a.created_at DESC NULLS LAST, a.email
				LIMIT ${input.pageSize} OFFSET ${input.page * input.pageSize}`;

			return {
				total: rows[0]?.total ?? 0,
				rows: rows.map(({ total: _, ...row }) => row),
			};
		}),
	setRole: adminProcedure
		.input(
			z.object({
				id: z.string().min(1),
				role: z.enum(['user', 'admin']),
			}),
		)
		.mutation(async ({ ctx, input }) => {
			if (input.id === ctx.session.user.id) {
				throw new TRPCError({
					code: 'BAD_REQUEST',
					message: 'You cannot change your own role.',
				});
			}

			await ctx.db.$transaction(async (tx) => {
				await lockAdmins(tx, ctx.session.user.id);
				const { count } = await tx.user.updateMany({
					where: { id: input.id },
					data: { role: input.role, updatedAt: new Date() },
				});
				if (count === 0) throw new TRPCError({ code: 'NOT_FOUND' });
			});
		}),
	setBlocked: adminProcedure
		.input(z.object({ email: emailInput, blocked: z.boolean() }))
		.mutation(async ({ ctx, input }) => {
			refuseSelf(ctx.user.email, input.email);

			await ctx.db.$transaction(async (tx) => {
				await lockAdmins(tx, ctx.session.user.id);

				if (!input.blocked) {
					await tx.user_block.deleteMany({
						where: { email: input.email },
					});
					return;
				}

				await tx.user_block.upsert({
					where: { email: input.email },
					create: { email: input.email, created_by: ctx.user.email },
					update: {},
				});
				await endSessions(tx, input.email);
			});
		}),
	signOut: adminProcedure
		.input(z.object({ email: emailInput }))
		.mutation(async ({ ctx, input }) => {
			await ctx.db.$transaction((tx) => endSessions(tx, input.email));
		}),
});

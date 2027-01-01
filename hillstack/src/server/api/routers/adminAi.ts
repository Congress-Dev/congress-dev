import { TRPCError } from '@trpc/server';
import { Prisma } from 'generated/prisma/client';
import { cookies } from 'next/headers';
import { z } from 'zod';
import { adminProcedure, createTRPCRouter } from '~/server/api/trpc';
import type { db } from '~/server/db';
import { findPromptProblem, nextVersion } from '~/utils/prompt';

const FASTAPI_URL = process.env.FASTAPI_URL ?? 'http://localhost:8080';

const promptParts = z.array(z.array(z.string()));
const price = z.number().min(0).max(10_000).nullable();
const modelId = z.number().int().positive();
// What an embedding model needs. Empty uses what the importer knows about the model
const embeddingSettings = {
	context: z.number().int().min(64).max(1_000_000).nullable(),
	document_prefix: z.string().max(1000).nullable(),
	query_prefix: z.string().max(1000).nullable(),
};

const providerModels = z.object({
	available: z.boolean(),
	models: z.array(z.string()),
	detail: z.string().nullable(),
});

const testResponse = z.object({
	response: z.string(),
	input_tokens: z.number(),
	output_tokens: z.number(),
	cost: z.number().nullable(),
	seconds: z.number(),
});

/**
 * Calls the service that reaches the models. It checks the session itself, so the token is
 * passed on instead of trusting that the call comes from this server.
 */
async function callService(path: string, body?: unknown): Promise<unknown> {
	const jar = await cookies();
	const token =
		jar.get('__Secure-authjs.session-token') ??
		jar.get('authjs.session-token');

	let response: Response;
	try {
		response = await fetch(`${FASTAPI_URL}/admin/ai/${path}`, {
			method: body ? 'POST' : 'GET',
			headers: {
				Authorization: `Bearer ${token?.value ?? ''}`,
				'Content-Type': 'application/json',
			},
			body: body ? JSON.stringify(body) : undefined,
			cache: 'no-store',
			signal: AbortSignal.timeout(150_000),
		});
	} catch {
		throw new TRPCError({
			code: 'INTERNAL_SERVER_ERROR',
			message: 'The model service did not answer.',
		});
	}

	const result = await response.json().catch(() => null);
	if (!response.ok) {
		throw new TRPCError({
			code: 'INTERNAL_SERVER_ERROR',
			message:
				typeof result?.detail === 'string'
					? result.detail
					: `The model service answered with ${response.status}.`,
		});
	}

	return result;
}

async function checkModel(
	database: typeof db,
	id: number | null,
	kind: 'text' | 'embedding',
) {
	if (id === null) return;

	const model = await database.llm_model.findUnique({
		where: { llm_model_id: id },
	});
	if (!model?.enabled) {
		throw new TRPCError({
			code: 'BAD_REQUEST',
			message: 'That model does not exist or is turned off.',
		});
	}
	if (model.kind !== kind) {
		throw new TRPCError({
			code: 'BAD_REQUEST',
			message:
				kind === 'embedding'
					? 'This task needs an embedding model.'
					: 'This task needs a model that writes answers.',
		});
	}
}

async function setProvider(
	database: typeof db,
	provider: 'ollama' | 'gemini',
	updatedBy: string,
	values: { api_key?: string | null; base_url?: string },
) {
	const data = {
		...values,
		updated_at: new Date(),
		updated_by: updatedBy,
	};
	await database.llm_provider.upsert({
		where: { provider },
		create: { provider, ...data },
		update: data,
		select: { provider: true },
	});
}

export const adminAiRouter = createTRPCRouter({
	tasks: adminProcedure.query(async ({ ctx }) => {
		const tasks = await ctx.db.llm_task.findMany({
			include: {
				prompt: { select: { prompt_id: true, version: true } },
			},
			orderBy: { title: 'asc' },
		});

		return tasks.map((task) => ({
			...task,
			prompt_parts: promptParts.parse(task.prompt_parts),
		}));
	}),
	// How far each model is with the US Code, for the task that searches it
	embeddingProgress: adminProcedure.query(({ ctx }) =>
		ctx.db.usc_embedding_index.findMany({
			include: { model: { select: { provider: true, name: true } } },
			orderBy: { completed_at: { sort: 'desc', nulls: 'last' } },
		}),
	),
	models: adminProcedure.query(({ ctx }) =>
		ctx.db.llm_model.findMany({
			include: {
				task: { select: { title: true } },
				fallback_task: { select: { title: true } },
			},
			orderBy: [{ provider: 'asc' }, { name: 'asc' }],
		}),
	),
	// Only the end of a key ever leaves the database
	providers: adminProcedure.query(
		({ ctx }) =>
			ctx.db.$queryRaw<
				{
					provider: 'ollama' | 'gemini';
					base_url: string | null;
					key_end: string | null;
				}[]
			>`
				SELECT provider, base_url, right(api_key, 4) AS key_end
				FROM prompts.llm_provider ORDER BY provider`,
	),
	setGeminiKey: adminProcedure
		.input(z.object({ key: z.string().trim().max(500).nullable() }))
		.mutation(async ({ ctx, input }) => {
			if (input.key !== null && !/^[\w.-]{20,}$/.test(input.key)) {
				throw new TRPCError({
					code: 'BAD_REQUEST',
					message:
						'That does not look like a Gemini key. Copy the whole key and try again.',
				});
			}

			await setProvider(ctx.db, 'gemini', ctx.user.email, {
				api_key: input.key,
			});
		}),
	setOllamaAddress: adminProcedure
		.input(z.object({ address: z.string().trim().max(300) }))
		.mutation(async ({ ctx, input }) => {
			const url = URL.canParse(input.address)
				? new URL(input.address)
				: null;
			if (!url || !['http:', 'https:'].includes(url.protocol)) {
				throw new TRPCError({
					code: 'BAD_REQUEST',
					message:
						'The address should look like http://192.168.1.20:11434',
				});
			}

			await setProvider(ctx.db, 'ollama', ctx.user.email, {
				base_url: url.href.replace(/\/+$/, ''),
			});
		}),
	availableModels: adminProcedure.query(async () =>
		z
			.object({ ollama: providerModels, gemini: providerModels })
			.parse(await callService('available_models')),
	),
	updateTask: adminProcedure
		.input(
			z.object({
				key: z.string(),
				enabled: z.boolean(),
				prompt_id: z.number().int().positive().nullable(),
				llm_model_id: modelId.nullable(),
				fallback_model_id: modelId.nullable(),
			}),
		)
		.mutation(async ({ ctx, input }) => {
			const task = await ctx.db.llm_task.findUnique({
				where: { key: input.key },
			});
			if (!task) throw new TRPCError({ code: 'NOT_FOUND' });

			if (input.prompt_id !== null) {
				const prompt = await ctx.db.prompt.findUnique({
					where: { prompt_id: input.prompt_id },
				});
				if (prompt?.task_key !== task.key) {
					throw new TRPCError({
						code: 'BAD_REQUEST',
						message: 'That prompt belongs to another task.',
					});
				}
			}
			if (input.fallback_model_id !== null && !task.has_fallback) {
				throw new TRPCError({
					code: 'BAD_REQUEST',
					message: 'This task does not use a second model.',
				});
			}
			// Turning a task off always works, whatever happened to its models
			if (input.enabled) {
				const usesPrompt =
					promptParts.parse(task.prompt_parts).length > 0;
				if (
					(usesPrompt && input.prompt_id === null) ||
					input.llm_model_id === null
				) {
					throw new TRPCError({
						code: 'BAD_REQUEST',
						message: usesPrompt
							? 'Choose a prompt and a model first.'
							: 'Choose a model first.',
					});
				}
				const kind = usesPrompt ? 'text' : 'embedding';
				await checkModel(ctx.db, input.llm_model_id, kind);
				await checkModel(ctx.db, input.fallback_model_id, kind);
			}

			const { key, ...data } = input;
			await ctx.db.llm_task.update({
				where: { key },
				data: {
					...data,
					updated_at: new Date(),
					updated_by: ctx.user.email,
				},
			});
		}),
	prompts: adminProcedure
		.input(z.object({ taskKey: z.string() }))
		.query(({ ctx, input }) =>
			ctx.db.prompt.findMany({
				where: { task_key: input.taskKey },
				select: {
					prompt_id: true,
					version: true,
					description: true,
					prompt: true,
					created_at: true,
					created_by: true,
					_count: { select: { prompt_batch: true } },
				},
				orderBy: { prompt_id: 'desc' },
			}),
		),
	// There is no way to change a prompt, so results keep pointing at what made them
	createPrompt: adminProcedure
		.input(
			z.object({
				taskKey: z.string(),
				prompt: z.string().trim().min(1).max(50_000),
				description: z.string().trim().max(500),
				activate: z.boolean(),
			}),
		)
		.mutation(async ({ ctx, input }) => {
			const task = await ctx.db.llm_task.findUnique({
				where: { key: input.taskKey },
				include: { model: true },
			});
			if (!task) throw new TRPCError({ code: 'NOT_FOUND' });
			if (promptParts.parse(task.prompt_parts).length === 0) {
				throw new TRPCError({
					code: 'BAD_REQUEST',
					message: 'This task does not use prompts.',
				});
			}

			const text = input.prompt.replaceAll('\r\n', '\n');
			const problem = findPromptProblem(
				text,
				promptParts.parse(task.prompt_parts),
			);
			if (problem) {
				throw new TRPCError({ code: 'BAD_REQUEST', message: problem });
			}

			return ctx.db.$transaction(async (tx) => {
				// One new version of a task at a time, so they don't get the same number
				await tx.$queryRaw`
					SELECT key FROM prompts.llm_task
					WHERE key = ${task.key} FOR UPDATE`;
				const latest = await tx.prompt.findFirst({
					where: { task_key: task.key },
					orderBy: { prompt_id: 'desc' },
				});
				const created = await tx.prompt.create({
					data: {
						task_key: task.key,
						title: task.title,
						version: nextVersion(latest?.version),
						description: input.description || null,
						prompt: text,
						model: task.model
							? `${task.model.provider}/${task.model.name}`
							: '',
						created_by: ctx.user.email,
					},
					select: { prompt_id: true, version: true },
				});
				if (input.activate) {
					await tx.llm_task.update({
						where: { key: task.key },
						data: {
							prompt_id: created.prompt_id,
							updated_at: new Date(),
							updated_by: ctx.user.email,
						},
					});
				}

				return created;
			});
		}),
	createModel: adminProcedure
		.input(
			z.object({
				provider: z.enum(['ollama', 'gemini']),
				name: z
					.string()
					.trim()
					.min(1)
					.max(200)
					.regex(/^[\w.:/-]+$/, 'That is not a model name.'),
				kind: z.enum(['text', 'embedding']),
				input_price: price,
				output_price: price,
				...embeddingSettings,
			}),
		)
		.mutation(async ({ ctx, input }) => {
			if (input.kind === 'embedding' && input.provider !== 'ollama') {
				throw new TRPCError({
					code: 'BAD_REQUEST',
					message: 'Embedding models only work with Ollama.',
				});
			}
			const existing = await ctx.db.llm_model.findUnique({
				where: {
					provider_name: {
						provider: input.provider,
						name: input.name,
					},
				},
			});
			if (existing) {
				throw new TRPCError({
					code: 'CONFLICT',
					message: 'That model was already added.',
				});
			}

			await ctx.db.llm_model.create({ data: input });
		}),
	updateModel: adminProcedure
		.input(
			z.object({
				llm_model_id: modelId,
				enabled: z.boolean(),
				input_price: price,
				output_price: price,
				context: embeddingSettings.context.optional(),
				document_prefix: embeddingSettings.document_prefix.optional(),
				query_prefix: embeddingSettings.query_prefix.optional(),
			}),
		)
		.mutation(async ({ ctx, input }) => {
			const { llm_model_id, ...data } = input;

			if (!data.enabled) {
				const task = await ctx.db.llm_task.findFirst({
					where: {
						enabled: true,
						OR: [
							{ llm_model_id },
							{ fallback_model_id: llm_model_id },
						],
					},
				});
				if (task) {
					throw new TRPCError({
						code: 'CONFLICT',
						message: `${task.title} uses this model. Turn it off or choose another model first.`,
					});
				}
			}

			const { count } = await ctx.db.llm_model.updateMany({
				where: { llm_model_id },
				data,
			});
			if (count === 0) throw new TRPCError({ code: 'NOT_FOUND' });
		}),
	test: adminProcedure
		.input(
			z.object({
				llm_model_id: modelId,
				prompt: z.string().min(1).max(50_000),
				json_output: z.boolean(),
			}),
		)
		.mutation(async ({ input }) =>
			testResponse.parse(await callService('test', input)),
		),
	usage: adminProcedure
		.input(
			z.object({
				days: z.number().int().min(1).max(3650),
				by: z.enum(['task_model', 'task', 'model', 'day']),
			}),
		)
		.query(({ ctx, input }) => {
			const blank = Prisma.sql`NULL::text`;
			const task =
				input.by === 'task' || input.by === 'task_model'
					? Prisma.sql`task_key`
					: blank;
			const model =
				input.by === 'model' || input.by === 'task_model'
					? Prisma.sql`provider || '/' || model`
					: blank;
			const day =
				input.by === 'day'
					? Prisma.sql`to_char(created_at AT TIME ZONE 'UTC', 'YYYY-MM-DD')`
					: blank;

			return ctx.db.$queryRaw<
				{
					task_key: string | null;
					model: string | null;
					day: string | null;
					calls: number;
					failed: number;
					input_tokens: number;
					output_tokens: number;
					cost: number | null;
					seconds: number;
				}[]
			>`
				SELECT ${task} AS task_key, ${model} AS model, ${day} AS day,
					count(*)::int AS calls,
					count(error)::int AS failed,
					sum(input_tokens)::float AS input_tokens,
					sum(output_tokens)::float AS output_tokens,
					sum(cost) AS cost,
					(avg(duration_ms) / 1000)::float AS seconds
				FROM prompts.llm_usage
				WHERE created_at > now() - make_interval(days => ${input.days}::int)
				GROUP BY 1, 2, 3
				ORDER BY 3 DESC NULLS LAST,
					sum(input_tokens) + sum(output_tokens) DESC, 1, 2`;
		}),
});

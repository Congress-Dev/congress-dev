import { api, type RouterOutputs } from '~/trpc/react';

export type Task = RouterOutputs['adminAi']['tasks'][number];
export type Model = RouterOutputs['adminAi']['models'][number];

export function modelName(model: { provider: string; name: string }) {
	return `${model.provider === 'gemini' ? 'Gemini' : 'Ollama'} · ${model.name}`;
}

export function formatCost(value: number | null | undefined) {
	if (value === null || value === undefined) return '—';
	return `$${value.toFixed(value !== 0 && value < 1 ? 4 : 2)}`;
}

/** Tells for each model whether its provider offers it now, undefined if unknown */
export function useAvailability() {
	const { data } = api.adminAi.availableModels.useQuery(undefined, {
		staleTime: 60_000,
		retry: false,
	});

	return (model: { provider: string; name: string }) => {
		const provider = data?.[model.provider as 'ollama' | 'gemini'];
		if (!provider) return undefined;
		if (!provider.available) {
			return { ok: false, detail: provider.detail ?? 'Not available' };
		}
		return provider.models.includes(model.name)
			? { ok: true, detail: 'Available' }
			: {
					ok: false,
					detail:
						model.provider === 'ollama'
							? 'Not installed on the Ollama server'
							: 'Gemini does not offer this model',
				};
	};
}

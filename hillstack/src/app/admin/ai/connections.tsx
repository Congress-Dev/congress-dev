'use client';

import {
	Alert,
	Box,
	Button,
	Chip,
	CircularProgress,
	Link,
	Paper,
	TextField,
	Typography,
} from '@mui/material';
import { type ReactNode, useState } from 'react';
import { api } from '~/trpc/react';

type Provider = 'ollama' | 'gemini';

function ProviderCard({
	provider,
	title,
	children,
}: {
	provider: Provider;
	title: string;
	children: ReactNode;
}) {
	const { data, error, isFetching } = api.adminAi.availableModels.useQuery(
		undefined,
		{ staleTime: 60_000, retry: false },
	);
	const status = data?.[provider];

	return (
		<Paper sx={{ p: 2, mb: 2, maxWidth: 800 }} variant='outlined'>
			<Box sx={{ display: 'flex', gap: 1, alignItems: 'center', mb: 1 }}>
				<Typography component='h2' variant='h6'>
					{title}
				</Typography>
				{isFetching ? (
					<Chip label='Checking…' size='small' variant='outlined' />
				) : (
					status && (
						<Chip
							color={status.available ? 'success' : 'warning'}
							label={
								status.available
									? `Connected, ${status.models.length} models`
									: 'Not connected'
							}
							size='small'
							variant='outlined'
						/>
					)
				)}
			</Box>
			{children}
			{!isFetching && (error?.message ?? status?.detail) && (
				<Alert severity='warning' sx={{ mt: 2 }}>
					{error?.message ?? status?.detail}
				</Alert>
			)}
		</Paper>
	);
}

function useRefresh() {
	const utils = api.useUtils();

	return () =>
		Promise.all([
			utils.adminAi.providers.invalidate(),
			utils.adminAi.availableModels.invalidate(),
		]);
}

function Gemini({ keyEnd }: { keyEnd: string | null }) {
	const refresh = useRefresh();
	const [key, setKey] = useState('');
	const save = api.adminAi.setGeminiKey.useMutation({
		onSuccess: async () => {
			setKey('');
			await refresh();
		},
	});

	return (
		<ProviderCard provider='gemini' title='Gemini'>
			<Typography color='text.secondary' sx={{ mb: 1 }} variant='body2'>
				Google’s models. Create a key in{' '}
				<Link
					href='https://aistudio.google.com/apikey'
					rel='noopener noreferrer'
					target='_blank'
				>
					Google AI Studio
				</Link>
				, then paste it here.
			</Typography>
			<Box
				sx={{
					display: 'flex',
					flexWrap: 'wrap',
					gap: 1,
					alignItems: 'flex-start',
				}}
			>
				<TextField
					autoComplete='new-password'
					helperText={
						keyEnd
							? `A key ending in ${keyEnd} is saved. It can’t be shown again, only replaced.`
							: 'No key saved yet'
					}
					label={keyEnd ? 'New key' : 'Key'}
					onChange={(event) => setKey(event.target.value)}
					size='small'
					sx={{ flex: '1 1 260px' }}
					type='password'
					value={key}
				/>
				<Button
					disabled={save.isPending || !key.trim()}
					onClick={() => save.mutate({ key })}
					variant='contained'
				>
					Save
				</Button>
				{keyEnd && (
					<Button
						color='error'
						disabled={save.isPending}
						onClick={() => save.mutate({ key: null })}
					>
						Remove
					</Button>
				)}
			</Box>
			{save.error && <Alert severity='error'>{save.error.message}</Alert>}
		</ProviderCard>
	);
}

function Ollama({ address }: { address: string | null }) {
	const refresh = useRefresh();
	const [draft, setDraft] = useState(address ?? '');
	const save = api.adminAi.setOllamaAddress.useMutation({
		onSuccess: refresh,
	});

	return (
		<ProviderCard provider='ollama' title='Ollama'>
			<Typography color='text.secondary' sx={{ mb: 1 }} variant='body2'>
				Models that run on your own computer. They need no key, only the
				address of the computer.
			</Typography>
			<Box
				sx={{
					display: 'flex',
					flexWrap: 'wrap',
					gap: 1,
					alignItems: 'flex-start',
				}}
			>
				<TextField
					label='Address'
					onChange={(event) => setDraft(event.target.value)}
					placeholder='http://192.168.1.20:11434'
					size='small'
					sx={{ flex: '1 1 260px' }}
					value={draft}
				/>
				<Button
					disabled={
						save.isPending ||
						!draft.trim() ||
						draft.trim() === address
					}
					onClick={() => save.mutate({ address: draft })}
					variant='contained'
				>
					Save
				</Button>
			</Box>
			{save.error && <Alert severity='error'>{save.error.message}</Alert>}
		</ProviderCard>
	);
}

export function Connections() {
	const { data, error } = api.adminAi.providers.useQuery();

	if (error) return <Alert severity='error'>{error.message}</Alert>;
	if (!data) return <CircularProgress />;

	const find = (provider: Provider) =>
		data.find((row) => row.provider === provider);

	return (
		<>
			<Gemini keyEnd={find('gemini')?.key_end ?? null} />
			<Ollama address={find('ollama')?.base_url ?? null} />
		</>
	);
}

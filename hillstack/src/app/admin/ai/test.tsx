'use client';

import {
	Alert,
	Box,
	Button,
	FormControlLabel,
	MenuItem,
	Paper,
	Switch,
	TextField,
	Typography,
} from '@mui/material';
import { useState } from 'react';
import { api } from '~/trpc/react';
import { formatCost, modelName } from './shared';

export function TestPrompt() {
	const utils = api.useUtils();
	const models = api.adminAi.models.useQuery();
	const [modelId, setModelId] = useState<number | ''>('');
	const [prompt, setPrompt] = useState('');
	const [json, setJson] = useState(false);
	const test = api.adminAi.test.useMutation({
		onSettled: () => utils.adminAi.usage.invalidate(),
	});

	return (
		<Box sx={{ maxWidth: 900 }}>
			<Typography color='text.secondary' sx={{ mb: 1 }} variant='body2'>
				Sends a prompt to a model once. It counts as usage, and can cost
				money.
			</Typography>
			<TextField
				fullWidth
				label='Model'
				margin='dense'
				onChange={(event) => setModelId(Number(event.target.value))}
				select
				size='small'
				value={modelId}
			>
				{(models.data ?? [])
					.filter((model) => model.enabled && model.kind === 'text')
					.map((model) => (
						<MenuItem
							key={model.llm_model_id}
							value={model.llm_model_id}
						>
							{modelName(model)}
						</MenuItem>
					))}
			</TextField>
			<TextField
				fullWidth
				label='Prompt'
				margin='dense'
				maxRows={20}
				minRows={6}
				multiline
				onChange={(event) => setPrompt(event.target.value)}
				slotProps={{ htmlInput: { maxLength: 50_000 } }}
				value={prompt}
			/>
			<Box sx={{ display: 'flex', gap: 2, my: 1 }}>
				<Button
					disabled={
						test.isPending || modelId === '' || !prompt.trim()
					}
					onClick={() => {
						if (modelId === '') return;
						test.mutate({
							llm_model_id: modelId,
							prompt,
							json_output: json,
						});
					}}
					variant='contained'
				>
					{test.isPending ? 'Waiting for the model…' : 'Run'}
				</Button>
				<FormControlLabel
					control={
						<Switch
							checked={json}
							onChange={(_, checked) => setJson(checked)}
						/>
					}
					label='Ask for JSON, like the import tasks'
				/>
			</Box>
			{(models.error ?? test.error) && (
				<Alert severity='error'>
					{(models.error ?? test.error)?.message}
				</Alert>
			)}
			{test.data && (
				<Paper sx={{ p: 2 }} variant='outlined'>
					<Typography
						component='pre'
						sx={{
							whiteSpace: 'pre-wrap',
							wordBreak: 'break-word',
							m: 0,
							mb: 1,
						}}
						variant='body2'
					>
						{test.data.response || '(empty answer)'}
					</Typography>
					<Typography color='text.secondary' variant='body2'>
						{test.data.input_tokens.toLocaleString()} tokens in,{' '}
						{test.data.output_tokens.toLocaleString()} out,{' '}
						{test.data.seconds} seconds, cost{' '}
						{formatCost(test.data.cost)}
					</Typography>
				</Paper>
			)}
		</Box>
	);
}

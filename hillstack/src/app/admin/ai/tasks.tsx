'use client';

import {
	Alert,
	Box,
	Button,
	CircularProgress,
	FormControlLabel,
	MenuItem,
	Paper,
	Switch,
	TextField,
	Typography,
} from '@mui/material';
import { useState } from 'react';
import { api } from '~/trpc/react';
import { PromptDialog } from './promptDialog';
import { type Model, modelName, type Task, useAvailability } from './shared';

function ModelSelect({
	label,
	models,
	value,
	onChange,
	disabled,
	required,
}: {
	label: string;
	models: Model[];
	value: number | null;
	onChange: (value: number | null) => void;
	disabled: boolean;
	required?: boolean;
}) {
	const availability = useAvailability();
	const selected = models.find((model) => model.llm_model_id === value);
	const status = selected && availability(selected);

	return (
		<TextField
			disabled={disabled}
			error={status?.ok === false}
			helperText={status?.ok === false ? status.detail : ' '}
			label={label}
			onChange={(event) =>
				onChange(event.target.value ? Number(event.target.value) : null)
			}
			select
			size='small'
			sx={{ minWidth: 280, flex: 1 }}
			value={value ?? ''}
		>
			{!required && <MenuItem value=''>None</MenuItem>}
			{models
				.filter(
					(model) => model.enabled || model.llm_model_id === value,
				)
				.map((model) => (
					<MenuItem
						key={model.llm_model_id}
						value={model.llm_model_id}
					>
						{modelName(model)}
						{!model.enabled && ' (turned off)'}
					</MenuItem>
				))}
		</TextField>
	);
}

function EmbeddingProgress({ modelId }: { modelId: number | null }) {
	const { data, error } = api.adminAi.embeddingProgress.useQuery();

	if (error) return <Alert severity='error'>{error.message}</Alert>;
	if (!data) return null;

	const chosen = data.find((index) => index.llm_model_id === modelId);
	const count = (value: number) => value.toLocaleString('en-US');
	if (chosen?.completed_at) {
		return (
			<Typography color='text.secondary' variant='body2'>
				Search uses this model, with {count(chosen.sections)} sections.
			</Typography>
		);
	}

	const previous = data.find((index) => index.completed_at);
	return (
		<Alert severity='info'>
			{chosen
				? `This model has done ${count(chosen.sections_done)} of ${count(chosen.sections)} sections.`
				: 'This model starts after the next nightly import.'}{' '}
			Until it is done, search uses{' '}
			{previous ? modelName(previous.model) : 'ChromaDB'}.
		</Alert>
	);
}

function TaskCard({ task, models }: { task: Task; models: Model[] }) {
	const utils = api.useUtils();
	const [editing, setEditing] = useState(false);
	const usesPrompt = task.prompt_parts.length > 0;
	const offered = models.filter(
		(model) => model.kind === (usesPrompt ? 'text' : 'embedding'),
	);
	const update = api.adminAi.updateTask.useMutation({
		onSettled: () =>
			Promise.all([
				utils.adminAi.tasks.invalidate(),
				utils.adminAi.models.invalidate(),
			]),
	});

	const change = (
		values: Partial<
			Pick<Task, 'enabled' | 'llm_model_id' | 'fallback_model_id'>
		>,
	) =>
		update.mutate({
			key: task.key,
			enabled: task.enabled,
			prompt_id: task.prompt_id,
			llm_model_id: task.llm_model_id,
			fallback_model_id: task.fallback_model_id,
			...values,
		});

	return (
		<Paper sx={{ p: 2, mb: 2 }} variant='outlined'>
			<Box
				sx={{
					display: 'flex',
					justifyContent: 'space-between',
					alignItems: 'flex-start',
					gap: 2,
					mb: 2,
				}}
			>
				<Box>
					<Typography component='h2' variant='h6'>
						{task.title}
					</Typography>
					<Typography color='text.secondary' variant='body2'>
						{task.description}
					</Typography>
				</Box>
				<FormControlLabel
					control={
						<Switch
							checked={task.enabled}
							disabled={update.isPending}
							onChange={(_, enabled) => change({ enabled })}
						/>
					}
					label={task.enabled ? 'On' : 'Off'}
				/>
			</Box>
			<Box
				sx={{
					display: 'flex',
					flexWrap: 'wrap',
					gap: 2,
					alignItems: 'flex-start',
				}}
			>
				<ModelSelect
					disabled={update.isPending}
					label='Model'
					models={offered}
					onChange={(llm_model_id) => change({ llm_model_id })}
					required
					value={task.llm_model_id}
				/>
				{task.has_fallback && (
					<ModelSelect
						disabled={update.isPending}
						label='Second model'
						models={offered}
						onChange={(fallback_model_id) =>
							change({ fallback_model_id })
						}
						value={task.fallback_model_id}
					/>
				)}
				{usesPrompt && (
					<Button onClick={() => setEditing(true)} variant='outlined'>
						{task.prompt
							? `Prompt ${task.prompt.version}`
							: 'Add a prompt'}
					</Button>
				)}
			</Box>
			{task.key === 'uscode_search' && task.enabled && (
				<EmbeddingProgress modelId={task.llm_model_id} />
			)}
			{update.error && (
				<Alert severity='error'>{update.error.message}</Alert>
			)}
			{editing && (
				<PromptDialog onClose={() => setEditing(false)} task={task} />
			)}
		</Paper>
	);
}

export function Tasks() {
	const tasks = api.adminAi.tasks.useQuery();
	const models = api.adminAi.models.useQuery();
	const error = tasks.error ?? models.error;

	if (error) return <Alert severity='error'>{error.message}</Alert>;
	if (!tasks.data || !models.data) return <CircularProgress />;

	return (
		<>
			<Alert severity='info' sx={{ mb: 2 }}>
				Import tasks that are on run after the nightly import, for bills
				they have not looked at yet. A new prompt or model is used from
				the next bill on. Bills that were already done are not run
				again.
			</Alert>
			{tasks.data.map((task) => (
				<TaskCard key={task.key} models={models.data} task={task} />
			))}
		</>
	);
}

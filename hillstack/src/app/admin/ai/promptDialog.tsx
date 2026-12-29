'use client';

import {
	Alert,
	Box,
	Button,
	Checkbox,
	CircularProgress,
	Dialog,
	DialogActions,
	DialogContent,
	DialogTitle,
	FormControlLabel,
	MenuItem,
	TextField,
	Typography,
} from '@mui/material';
import { useState } from 'react';
import { api } from '~/trpc/react';
import { findPromptProblem } from '~/utils/prompt';
import type { Task } from './shared';

export function PromptDialog({
	task,
	onClose,
}: {
	task: Task;
	onClose: () => void;
}) {
	const utils = api.useUtils();
	const { data, error } = api.adminAi.prompts.useQuery({ taskKey: task.key });
	const [selectedId, setSelectedId] = useState(task.prompt_id);
	const [draft, setDraft] = useState<string | null>(null);
	const [description, setDescription] = useState('');
	const [activate, setActivate] = useState(true);

	const done = async () => {
		await Promise.all([
			utils.adminAi.tasks.invalidate(),
			utils.adminAi.prompts.invalidate({ taskKey: task.key }),
		]);
		onClose();
	};
	const create = api.adminAi.createPrompt.useMutation({ onSuccess: done });
	const update = api.adminAi.updateTask.useMutation({ onSuccess: done });

	const selected = data?.find((prompt) => prompt.prompt_id === selectedId);
	const text = draft ?? selected?.prompt ?? '';
	const changed = text.trim() !== (selected?.prompt ?? '').trim();
	const problem = changed ? findPromptProblem(text, task.prompt_parts) : null;
	const failure = error ?? create.error ?? update.error;
	const busy = create.isPending || update.isPending;

	return (
		<Dialog fullWidth maxWidth='lg' onClose={onClose} open>
			<DialogTitle>{task.title}: prompt</DialogTitle>
			<DialogContent>
				{!data && !error && <CircularProgress />}
				{data && (
					<>
						<TextField
							disabled={data.length === 0}
							fullWidth
							label='Version'
							margin='dense'
							onChange={(event) => {
								setSelectedId(Number(event.target.value));
								setDraft(null);
							}}
							select
							size='small'
							value={selected ? selectedId : ''}
						>
							{data.map((prompt) => (
								<MenuItem
									key={prompt.prompt_id}
									value={prompt.prompt_id}
								>
									{[
										prompt.version,
										prompt.prompt_id === task.prompt_id &&
											'in use',
										`${prompt._count.prompt_batch.toLocaleString()} runs`,
										prompt.created_by,
										prompt.description,
									]
										.filter(Boolean)
										.join(' · ')}
								</MenuItem>
							))}
						</TextField>
						<Typography color='text.secondary' variant='body2'>
							{task.prompt_parts
								.map(
									(names, index) =>
										`${task.prompt_parts.length > 1 ? `Part ${index + 1} fills in ` : 'Fills in '}${names.map((name) => `{${name}}`).join(', ')}`,
								)
								.join('. ')}
							.
							{task.prompt_parts.length > 1 &&
								' Separate the parts with =====.'}
						</Typography>
						<TextField
							error={problem !== null}
							fullWidth
							helperText={problem ?? ' '}
							label='Prompt'
							margin='dense'
							maxRows={24}
							minRows={10}
							multiline
							onChange={(event) => setDraft(event.target.value)}
							slotProps={{
								htmlInput: {
									style: {
										fontFamily: 'monospace',
										fontSize: 13,
									},
								},
							}}
							value={text}
						/>
						{changed && (
							<Box>
								<TextField
									fullWidth
									label='What changed (optional)'
									margin='dense'
									onChange={(event) =>
										setDescription(event.target.value)
									}
									size='small'
									slotProps={{
										htmlInput: { maxLength: 500 },
									}}
									value={description}
								/>
								<FormControlLabel
									control={
										<Checkbox
											checked={activate}
											onChange={(_, checked) =>
												setActivate(checked)
											}
										/>
									}
									label='Use it from now on'
								/>
							</Box>
						)}
					</>
				)}
				{failure && <Alert severity='error'>{failure.message}</Alert>}
			</DialogContent>
			<DialogActions>
				<Button onClick={onClose}>Close</Button>
				{changed ? (
					<Button
						disabled={busy || problem !== null || !text.trim()}
						onClick={() =>
							create.mutate({
								taskKey: task.key,
								prompt: text,
								description,
								activate,
							})
						}
						variant='contained'
					>
						Save as a new version
					</Button>
				) : (
					<Button
						disabled={
							busy || !selected || selectedId === task.prompt_id
						}
						onClick={() =>
							update.mutate({
								key: task.key,
								enabled: task.enabled,
								prompt_id: selectedId,
								llm_model_id: task.llm_model_id,
								fallback_model_id: task.fallback_model_id,
							})
						}
						variant='contained'
					>
						Use this version
					</Button>
				)}
			</DialogActions>
		</Dialog>
	);
}

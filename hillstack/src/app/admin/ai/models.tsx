'use client';

import {
	Alert,
	Autocomplete,
	Box,
	Button,
	Chip,
	CircularProgress,
	Dialog,
	DialogActions,
	DialogContent,
	DialogTitle,
	MenuItem,
	Paper,
	Switch,
	Table,
	TableBody,
	TableCell,
	TableContainer,
	TableHead,
	TableRow,
	TextField,
	Tooltip,
} from '@mui/material';
import { useState } from 'react';
import { api } from '~/trpc/react';
import { type Model, modelName, useAvailability } from './shared';

type Provider = 'ollama' | 'gemini';
type Kind = 'text' | 'embedding';

const parsePrice = (value: string) =>
	value.trim() === '' ? null : Number(value);
const isPrice = (value: string) => {
	const price = parsePrice(value);
	return price === null || (Number.isFinite(price) && price >= 0);
};

const parseContext = (value: string) =>
	value.trim() === '' ? null : Number(value);
const isContext = (value: string) => {
	const context = parseContext(value);
	return (
		context === null ||
		(Number.isInteger(context) && context >= 64 && context <= 1_000_000)
	);
};

// Adds a model, or changes the settings of an existing one
function ModelDialog({
	model,
	onClose,
}: {
	model: Model | null;
	onClose: () => void;
}) {
	const utils = api.useUtils();
	const [provider, setProvider] = useState<Provider>('gemini');
	const [name, setName] = useState('');
	const [kind, setKind] = useState<Kind>(
		model?.kind === 'embedding' ? 'embedding' : 'text',
	);
	const [context, setContext] = useState(model?.context?.toString() ?? '');
	const [documentPrefix, setDocumentPrefix] = useState(
		model?.document_prefix ?? '',
	);
	const [queryPrefix, setQueryPrefix] = useState(model?.query_prefix ?? '');
	const [inputPrice, setInputPrice] = useState(
		model?.input_price?.toString() ?? '',
	);
	const [outputPrice, setOutputPrice] = useState(
		model?.output_price?.toString() ?? '',
	);
	const available = api.adminAi.availableModels.useQuery(undefined, {
		staleTime: 60_000,
		retry: false,
	});

	const onSuccess = async () => {
		await utils.adminAi.models.invalidate();
		onClose();
	};
	const create = api.adminAi.createModel.useMutation({ onSuccess });
	const update = api.adminAi.updateModel.useMutation({ onSuccess });
	const error = create.error ?? update.error;
	const offer = available.data?.[provider];

	const save = () => {
		const embedding = kind === 'embedding';
		const settings = {
			input_price: parsePrice(inputPrice),
			output_price: parsePrice(outputPrice),
			context: embedding ? parseContext(context) : null,
			// Not trimmed, most of them end with a space
			document_prefix: (embedding && documentPrefix) || null,
			query_prefix: (embedding && queryPrefix) || null,
		};
		if (model) {
			update.mutate({
				llm_model_id: model.llm_model_id,
				enabled: model.enabled,
				...settings,
			});
		} else {
			create.mutate({ provider, name, kind, ...settings });
		}
	};

	return (
		<Dialog fullWidth maxWidth='sm' onClose={onClose} open>
			<DialogTitle>
				{model ? `Settings of ${model.name}` : 'Add a model'}
			</DialogTitle>
			<DialogContent>
				{!model && (
					<>
						<TextField
							fullWidth
							label='Provider'
							margin='dense'
							onChange={(event) => {
								const value = event.target.value as Provider;
								setProvider(value);
								setName('');
								if (value === 'gemini') setKind('text');
							}}
							select
							value={provider}
						>
							<MenuItem value='gemini'>Gemini</MenuItem>
							<MenuItem value='ollama'>Ollama</MenuItem>
						</TextField>
						<TextField
							disabled={provider !== 'ollama'}
							fullWidth
							label='Kind'
							margin='dense'
							onChange={(event) =>
								setKind(event.target.value as Kind)
							}
							select
							value={kind}
						>
							<MenuItem value='text'>Writes answers</MenuItem>
							<MenuItem value='embedding'>
								Embedding, for search
							</MenuItem>
						</TextField>
						<Autocomplete
							freeSolo
							inputValue={name}
							onInputChange={(_, value) => setName(value)}
							options={offer?.models ?? []}
							renderInput={(params) => (
								<TextField
									{...params}
									helperText={
										available.error?.message ??
										offer?.detail ??
										' '
									}
									label='Model'
									margin='dense'
								/>
							)}
						/>
					</>
				)}
				<Box sx={{ display: 'flex', gap: 2 }}>
					<TextField
						error={!isPrice(inputPrice)}
						fullWidth
						helperText='Leave empty if it costs nothing per token'
						label='Input, $ per million tokens'
						margin='dense'
						onChange={(event) => setInputPrice(event.target.value)}
						value={inputPrice}
					/>
					<TextField
						error={!isPrice(outputPrice)}
						fullWidth
						label='Output, $ per million tokens'
						margin='dense'
						onChange={(event) => setOutputPrice(event.target.value)}
						value={outputPrice}
					/>
				</Box>
				{kind === 'embedding' && (
					<>
						<TextField
							error={!isContext(context)}
							fullWidth
							helperText='These three can stay empty for well-known models. Changing the words before a section makes the nightly import do all sections again.'
							label='Most tokens it takes'
							margin='dense'
							onChange={(event) => setContext(event.target.value)}
							value={context}
						/>
						<TextField
							fullWidth
							label='Words before a section'
							margin='dense'
							multiline
							onChange={(event) =>
								setDocumentPrefix(event.target.value)
							}
							value={documentPrefix}
						/>
						<TextField
							fullWidth
							label='Words before a search'
							margin='dense'
							multiline
							onChange={(event) =>
								setQueryPrefix(event.target.value)
							}
							value={queryPrefix}
						/>
					</>
				)}
				{error && <Alert severity='error'>{error.message}</Alert>}
			</DialogContent>
			<DialogActions>
				<Button onClick={onClose}>Cancel</Button>
				<Button
					disabled={
						create.isPending ||
						update.isPending ||
						(!model && !name.trim()) ||
						!isPrice(inputPrice) ||
						!isPrice(outputPrice) ||
						(kind === 'embedding' && !isContext(context))
					}
					onClick={save}
					variant='contained'
				>
					Save
				</Button>
			</DialogActions>
		</Dialog>
	);
}

export function Models() {
	const utils = api.useUtils();
	const { data, error } = api.adminAi.models.useQuery();
	const update = api.adminAi.updateModel.useMutation({
		onSettled: () => utils.adminAi.models.invalidate(),
	});
	const availability = useAvailability();
	const [dialog, setDialog] = useState<{ model: Model | null } | null>(null);

	if (error) return <Alert severity='error'>{error.message}</Alert>;
	if (!data) return <CircularProgress />;

	const price = (value: number | null) =>
		value === null ? '—' : `$${value}`;

	return (
		<>
			<Button
				onClick={() => setDialog({ model: null })}
				sx={{ mb: 2 }}
				variant='contained'
			>
				Add a model
			</Button>
			{update.error && (
				<Alert severity='error' sx={{ mb: 2 }}>
					{update.error.message}
				</Alert>
			)}
			<TableContainer component={Paper} variant='outlined'>
				<Table size='small'>
					<TableHead>
						<TableRow>
							<TableCell>Model</TableCell>
							<TableCell>Kind</TableCell>
							<TableCell>Status</TableCell>
							<TableCell>Used by</TableCell>
							<TableCell align='right'>Input / million</TableCell>
							<TableCell align='right'>
								Output / million
							</TableCell>
							<TableCell />
							<TableCell>On</TableCell>
						</TableRow>
					</TableHead>
					<TableBody>
						{data.map((model) => {
							const status = availability(model);
							const tasks = new Set(
								[...model.task, ...model.fallback_task].map(
									({ title }) => title,
								),
							);

							return (
								<TableRow key={model.llm_model_id}>
									<TableCell>{modelName(model)}</TableCell>
									<TableCell>
										{model.kind === 'embedding'
											? 'Embedding'
											: 'Text'}
									</TableCell>
									<TableCell>
										{status ? (
											<Tooltip title={status.detail}>
												<Chip
													color={
														status.ok
															? 'success'
															: 'warning'
													}
													label={
														status.ok
															? 'Available'
															: 'Not available'
													}
													size='small'
													variant='outlined'
												/>
											</Tooltip>
										) : (
											'—'
										)}
									</TableCell>
									<TableCell>
										{[...tasks].join(', ') || '—'}
									</TableCell>
									<TableCell align='right'>
										{price(model.input_price)}
									</TableCell>
									<TableCell align='right'>
										{price(model.output_price)}
									</TableCell>
									<TableCell>
										<Button
											onClick={() => setDialog({ model })}
											size='small'
										>
											Edit
										</Button>
									</TableCell>
									<TableCell>
										<Switch
											checked={model.enabled}
											disabled={update.isPending}
											onChange={(_, enabled) =>
												update.mutate({
													llm_model_id:
														model.llm_model_id,
													enabled,
													input_price:
														model.input_price,
													output_price:
														model.output_price,
												})
											}
											slotProps={{
												input: {
													'aria-label': `Use ${model.name}`,
												},
											}}
										/>
									</TableCell>
								</TableRow>
							);
						})}
					</TableBody>
				</Table>
			</TableContainer>
			{dialog && (
				<ModelDialog
					model={dialog.model}
					onClose={() => setDialog(null)}
				/>
			)}
		</>
	);
}

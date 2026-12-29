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

const parsePrice = (value: string) =>
	value.trim() === '' ? null : Number(value);
const isPrice = (value: string) => {
	const price = parsePrice(value);
	return price === null || (Number.isFinite(price) && price >= 0);
};

// Adds a model, or changes the prices of an existing one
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
		const prices = {
			input_price: parsePrice(inputPrice),
			output_price: parsePrice(outputPrice),
		};
		if (model) {
			update.mutate({
				llm_model_id: model.llm_model_id,
				enabled: model.enabled,
				...prices,
			});
		} else {
			create.mutate({ provider, name, ...prices });
		}
	};

	return (
		<Dialog fullWidth maxWidth='sm' onClose={onClose} open>
			<DialogTitle>
				{model ? `Prices of ${model.name}` : 'Add a model'}
			</DialogTitle>
			<DialogContent>
				{!model && (
					<>
						<TextField
							fullWidth
							label='Provider'
							margin='dense'
							onChange={(event) => {
								setProvider(event.target.value as Provider);
								setName('');
							}}
							select
							value={provider}
						>
							<MenuItem value='gemini'>Gemini</MenuItem>
							<MenuItem value='ollama'>Ollama</MenuItem>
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
						!isPrice(outputPrice)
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
											Edit prices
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

'use client';

import {
	Alert,
	Box,
	CircularProgress,
	MenuItem,
	Paper,
	Table,
	TableBody,
	TableCell,
	TableContainer,
	TableHead,
	TableRow,
	TextField,
	Typography,
} from '@mui/material';
import { useState } from 'react';
import { api, type RouterInputs } from '~/trpc/react';
import { formatCost } from './shared';

type GroupBy = RouterInputs['adminAi']['usage']['by'];

export function Usage() {
	const [days, setDays] = useState(30);
	const [by, setBy] = useState<GroupBy>('task_model');
	const { data, error } = api.adminAi.usage.useQuery({ days, by });
	const tasks = api.adminAi.tasks.useQuery();

	const taskTitle = (key: string | null) =>
		key === 'admin_test'
			? 'Tests by admins'
			: (tasks.data?.find((task) => task.key === key)?.title ?? key);

	const showTask = by === 'task' || by === 'task_model';
	const showModel = by === 'model' || by === 'task_model';
	const sum = (get: (row: NonNullable<typeof data>[number]) => number) =>
		(data ?? []).reduce((total, row) => total + get(row), 0);

	return (
		<>
			<Box sx={{ display: 'flex', flexWrap: 'wrap', gap: 2, mb: 2 }}>
				<TextField
					label='Period'
					onChange={(event) => setDays(Number(event.target.value))}
					select
					size='small'
					sx={{ minWidth: 160 }}
					value={days}
				>
					<MenuItem value={1}>Last 24 hours</MenuItem>
					<MenuItem value={7}>Last 7 days</MenuItem>
					<MenuItem value={30}>Last 30 days</MenuItem>
					<MenuItem value={365}>Last year</MenuItem>
				</TextField>
				<TextField
					label='Show by'
					onChange={(event) => setBy(event.target.value as GroupBy)}
					select
					size='small'
					sx={{ minWidth: 180 }}
					value={by}
				>
					<MenuItem value='task_model'>Task and model</MenuItem>
					<MenuItem value='task'>Task</MenuItem>
					<MenuItem value='model'>Model</MenuItem>
					<MenuItem value='day'>Day (UTC)</MenuItem>
				</TextField>
			</Box>
			{error && <Alert severity='error'>{error.message}</Alert>}
			{!data && !error && <CircularProgress />}
			{data?.length === 0 && (
				<Typography color='text.secondary'>
					No model was used in this period.
				</Typography>
			)}
			{data && data.length > 0 && (
				<TableContainer component={Paper} variant='outlined'>
					<Table size='small'>
						<TableHead>
							<TableRow>
								{showTask && <TableCell>Task</TableCell>}
								{showModel && <TableCell>Model</TableCell>}
								{by === 'day' && <TableCell>Day</TableCell>}
								<TableCell align='right'>Calls</TableCell>
								<TableCell align='right'>Failed</TableCell>
								<TableCell align='right'>
									Input tokens
								</TableCell>
								<TableCell align='right'>
									Output tokens
								</TableCell>
								<TableCell align='right'>
									Average seconds
								</TableCell>
								<TableCell align='right'>
									Estimated cost
								</TableCell>
							</TableRow>
						</TableHead>
						<TableBody>
							{data.map((row) => (
								<TableRow
									key={`${row.task_key} ${row.model} ${row.day}`}
								>
									{showTask && (
										<TableCell>
											{taskTitle(row.task_key)}
										</TableCell>
									)}
									{showModel && (
										<TableCell>{row.model}</TableCell>
									)}
									{by === 'day' && (
										<TableCell>{row.day}</TableCell>
									)}
									<TableCell align='right'>
										{row.calls.toLocaleString()}
									</TableCell>
									<TableCell align='right'>
										{row.failed.toLocaleString()}
									</TableCell>
									<TableCell align='right'>
										{row.input_tokens.toLocaleString()}
									</TableCell>
									<TableCell align='right'>
										{row.output_tokens.toLocaleString()}
									</TableCell>
									<TableCell align='right'>
										{row.seconds.toFixed(1)}
									</TableCell>
									<TableCell align='right'>
										{formatCost(row.cost)}
									</TableCell>
								</TableRow>
							))}
							<TableRow sx={{ '& td': { fontWeight: 'bold' } }}>
								<TableCell
									colSpan={by === 'task_model' ? 2 : 1}
								>
									Total
								</TableCell>
								<TableCell align='right'>
									{sum((row) => row.calls).toLocaleString()}
								</TableCell>
								<TableCell align='right'>
									{sum((row) => row.failed).toLocaleString()}
								</TableCell>
								<TableCell align='right'>
									{sum(
										(row) => row.input_tokens,
									).toLocaleString()}
								</TableCell>
								<TableCell align='right'>
									{sum(
										(row) => row.output_tokens,
									).toLocaleString()}
								</TableCell>
								<TableCell />
								<TableCell align='right'>
									{formatCost(sum((row) => row.cost ?? 0))}
								</TableCell>
							</TableRow>
						</TableBody>
					</Table>
				</TableContainer>
			)}
			<Typography color='text.secondary' sx={{ mt: 1 }} variant='body2'>
				The cost uses the prices set under Models when each call was
				made. It does not know about a free tier, so it can be higher
				than the bill.
			</Typography>
		</>
	);
}

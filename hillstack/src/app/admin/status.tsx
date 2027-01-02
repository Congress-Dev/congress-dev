'use client';

import {
	Alert,
	Box,
	FormControlLabel,
	Paper,
	Switch,
	Tab,
	Tabs,
	Typography,
} from '@mui/material';
import { DataGrid, type GridColDef } from '@mui/x-data-grid';
import { useState } from 'react';
import { PageContainer } from '~/components/ui';
import { api, type RouterOutputs } from '~/trpc/react';
import { AdminHeader } from './nav';

type BillImport = RouterOutputs['admin']['billImports']['rows'][number];
type Release = RouterOutputs['admin']['uscReleases'][number];
type PromptRun = RouterOutputs['admin']['promptRuns']['rows'][number];

const PAGE_SIZES = [25, 50, 100];

// The import columns have no time zone, so show them as stored
function formatTime(value: Date | null | undefined) {
	return value ? value.toISOString().slice(0, 16).replace('T', ' ') : '—';
}

function billName(version: BillImport | PromptRun['legislation_version']) {
	const bill = version?.legislation;
	if (!bill) return '—';

	const type = bill.legislation_type ?? '';
	const session = bill.congress?.session_number;

	return `${session ? `${session} · ` : ''}${bill.chamber ?? ''} ${type} ${bill.number ?? ''} (${version.legislation_version ?? '?'})`;
}

const billColumns: GridColDef<BillImport>[] = [
	{
		field: 'bill',
		headerName: 'Bill',
		width: 220,
		valueGetter: (_, row) => billName(row),
	},
	{
		field: 'title',
		headerName: 'Title',
		flex: 1,
		minWidth: 200,
		valueGetter: (_, row) => row.legislation?.title ?? '',
	},
	{
		field: 'created_at',
		headerName: 'Started',
		width: 160,
		valueFormatter: formatTime,
	},
	{
		field: 'completed_at',
		headerName: 'Completed',
		width: 160,
		valueFormatter: formatTime,
	},
];

const releaseColumns: GridColDef<Release>[] = [
	{ field: 'short_title', headerName: 'Release', flex: 1, minWidth: 200 },
	{
		field: 'effective_date',
		headerName: 'Effective',
		width: 140,
		valueFormatter: (value: Date | null) =>
			value ? value.toISOString().slice(0, 10) : '—',
	},
	{
		field: 'created_at',
		headerName: 'Imported',
		width: 160,
		valueFormatter: formatTime,
	},
];

const promptColumns: GridColDef<PromptRun>[] = [
	{
		field: 'prompt',
		headerName: 'Prompt',
		flex: 1,
		minWidth: 180,
		valueGetter: (_, row) => row.prompt?.title ?? '—',
	},
	{
		field: 'model',
		headerName: 'Model',
		width: 160,
		valueGetter: (_, row) => row.model ?? row.prompt?.model ?? '—',
	},
	{
		field: 'bill',
		headerName: 'Bill',
		width: 220,
		valueGetter: (_, row) => billName(row.legislation_version),
	},
	{
		field: 'created_at',
		headerName: 'Started',
		width: 160,
		valueFormatter: formatTime,
	},
	{
		field: 'completed_at',
		headerName: 'Completed',
		width: 160,
		valueFormatter: formatTime,
	},
	{ field: 'attempted', headerName: 'Attempted', width: 100 },
	{ field: 'successful', headerName: 'Succeeded', width: 100 },
	{ field: 'failed', headerName: 'Failed', width: 90 },
	{ field: 'skipped', headerName: 'Skipped', width: 90 },
];

function Stat({ label, value }: { label: string; value: string }) {
	return (
		<Paper sx={{ p: 2, minWidth: 180, flex: 1 }} variant='outlined'>
			<Typography color='text.secondary' variant='body2'>
				{label}
			</Typography>
			<Typography variant='h5'>{value}</Typography>
		</Paper>
	);
}

function BillImports() {
	const [paginationModel, setPaginationModel] = useState({
		page: 0,
		pageSize: 25,
	});
	const [unfinishedOnly, setUnfinishedOnly] = useState(false);

	const { data, isLoading, error } = api.admin.billImports.useQuery({
		...paginationModel,
		unfinishedOnly,
	});

	if (error) return <Alert severity='error'>{error.message}</Alert>;

	return (
		<>
			<FormControlLabel
				control={
					<Switch
						checked={unfinishedOnly}
						onChange={(_, checked) => {
							setUnfinishedOnly(checked);
							setPaginationModel((m) => ({ ...m, page: 0 }));
						}}
					/>
				}
				label='Only bills not marked complete'
			/>
			<DataGrid
				autoHeight
				columns={billColumns}
				disableColumnFilter
				disableColumnSorting
				getRowId={(row) => row.legislation_version_id}
				loading={isLoading}
				onPaginationModelChange={setPaginationModel}
				pageSizeOptions={PAGE_SIZES}
				paginationMode='server'
				paginationModel={paginationModel}
				rowCount={data?.total ?? 0}
				rows={data?.rows ?? []}
			/>
		</>
	);
}

function UscReleases() {
	const { data, isLoading, error } = api.admin.uscReleases.useQuery();

	if (error) return <Alert severity='error'>{error.message}</Alert>;

	return (
		<DataGrid
			autoHeight
			columns={releaseColumns}
			getRowId={(row) => row.usc_release_id}
			initialState={{
				pagination: { paginationModel: { page: 0, pageSize: 25 } },
			}}
			loading={isLoading}
			pageSizeOptions={PAGE_SIZES}
			rows={data ?? []}
		/>
	);
}

function PromptRuns() {
	const [paginationModel, setPaginationModel] = useState({
		page: 0,
		pageSize: 25,
	});

	const { data, isLoading, error } =
		api.admin.promptRuns.useQuery(paginationModel);

	if (error) return <Alert severity='error'>{error.message}</Alert>;

	return (
		<DataGrid
			autoHeight
			columns={promptColumns}
			disableColumnFilter
			disableColumnSorting
			getRowId={(row) => row.prompt_batch_id}
			loading={isLoading}
			onPaginationModelChange={setPaginationModel}
			pageSizeOptions={PAGE_SIZES}
			paginationMode='server'
			paginationModel={paginationModel}
			rowCount={data?.total ?? 0}
			rows={data?.rows ?? []}
		/>
	);
}

export function Status() {
	const [tab, setTab] = useState(0);
	const { data, error } = api.admin.summary.useQuery();
	const count = (value: number | undefined) =>
		value === undefined ? '…' : value.toLocaleString();

	return (
		<>
			<AdminHeader title='Platform status' />
			<PageContainer sx={{ py: 3 }}>
				{error && <Alert severity='error'>{error.message}</Alert>}
				<Box sx={{ display: 'flex', flexWrap: 'wrap', gap: 2, mb: 2 }}>
					<Stat label='Bill versions' value={count(data?.versions)} />
					<Stat
						label='Not marked complete'
						value={count(data?.unfinished)}
					/>
					<Stat
						label='Last bill import started'
						value={formatTime(data?.lastStarted)}
					/>
					<Stat
						label='Last bill import completed'
						value={formatTime(data?.lastCompleted)}
					/>
					<Stat label='Prompt runs' value={count(data?.promptRuns)} />
					<Stat
						label='Failed prompt items'
						value={count(data?.promptFailures)}
					/>
				</Box>
				<Alert severity='info' sx={{ mb: 2 }}>
					A bill that is not marked complete is either still
					importing, was interrupted, or was imported before
					completion times were recorded. Sponsor, action, vote,
					status and committee imports do not keep run records, so
					they are not shown here.
				</Alert>
				<Tabs
					onChange={(_, value: number) => setTab(value)}
					value={tab}
				>
					<Tab label='Bills' />
					<Tab label='US Code releases' />
					<Tab label='Prompt runs' />
				</Tabs>
				<Box sx={{ pt: 2 }}>
					{tab === 0 && <BillImports />}
					{tab === 1 && <UscReleases />}
					{tab === 2 && <PromptRuns />}
				</Box>
			</PageContainer>
		</>
	);
}

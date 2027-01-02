'use client';

import {
	Alert,
	Box,
	Button,
	Chip,
	Dialog,
	DialogActions,
	DialogContent,
	DialogContentText,
	DialogTitle,
	TextField,
	Tooltip,
	Typography,
} from '@mui/material';
import { DataGrid, type GridColDef } from '@mui/x-data-grid';
import { useState } from 'react';
import { PageContainer } from '~/components/ui';
import { api, type RouterOutputs } from '~/trpc/react';
import { useDebounce } from '~/utils/useDebounce';
import { AdminHeader } from '../nav';

type User = RouterOutputs['adminUsers']['list']['rows'][number];
type Action = 'admin' | 'user' | 'block' | 'unblock' | 'signOut';

const formatDate = (value: Date | null) =>
	value ? value.toISOString().slice(0, 10) : '—';

const ACTIONS: Record<Action, { label: string; explain: string }> = {
	admin: {
		label: 'Make admin',
		explain:
			'can then see and change everything on the admin pages, including other users.',
	},
	user: {
		label: 'Remove admin',
		explain: 'can then no longer use the admin pages.',
	},
	block: {
		label: 'Block',
		explain:
			'is signed out and can’t sign in on congress.dev or beta.congress.dev until unblocked. Nothing is deleted.',
	},
	unblock: { label: 'Unblock', explain: 'can then sign in again.' },
	signOut: {
		label: 'Sign out',
		explain: 'is signed out on all devices, and can sign in again.',
	},
};

export function Users({ ownEmail }: { ownEmail: string }) {
	const utils = api.useUtils();
	const [paginationModel, setPaginationModel] = useState({
		page: 0,
		pageSize: 25,
	});
	const [search, setSearch] = useState('');
	const debouncedSearch = useDebounce(search, 300);
	const [pending, setPending] = useState<{
		user: User;
		action: Action;
	} | null>(null);

	const { data, isLoading, error } = api.adminUsers.list.useQuery({
		...paginationModel,
		search: debouncedSearch,
	});

	const onSuccess = async () => {
		await utils.adminUsers.list.invalidate();
		setPending(null);
	};
	const setRole = api.adminUsers.setRole.useMutation({ onSuccess });
	const setBlocked = api.adminUsers.setBlocked.useMutation({ onSuccess });
	const signOut = api.adminUsers.signOut.useMutation({ onSuccess });
	const mutations = [setRole, setBlocked, signOut];

	const open = (user: User, action: Action) => {
		for (const mutation of mutations) mutation.reset();
		setPending({ user, action });
	};

	const confirm = () => {
		if (!pending) return;
		const { user, action } = pending;

		if (action === 'signOut') {
			signOut.mutate({ email: user.email });
		} else if (action === 'block' || action === 'unblock') {
			setBlocked.mutate({
				email: user.email,
				blocked: action === 'block',
			});
		} else if (user.id) {
			setRole.mutate({ id: user.id, role: action });
		}
	};

	const columns: GridColDef<User>[] = [
		{ field: 'email', headerName: 'Email', flex: 1, minWidth: 220 },
		{ field: 'name', headerName: 'Name', width: 180 },
		{
			field: 'role',
			headerName: 'Status',
			width: 160,
			renderCell: ({ row }) => (
				<Box
					sx={{
						display: 'flex',
						gap: 0.5,
						alignItems: 'center',
						height: '100%',
					}}
				>
					{row.role === 'admin' && (
						<Chip color='primary' label='Admin' size='small' />
					)}
					{row.blocked_at && (
						<Tooltip
							title={`By ${row.blocked_by} on ${formatDate(row.blocked_at)}`}
						>
							<Chip color='error' label='Blocked' size='small' />
						</Tooltip>
					)}
					{row.signed_in && !row.blocked_at && (
						<Chip
							label='Signed in'
							size='small'
							variant='outlined'
						/>
					)}
				</Box>
			),
		},
		{
			field: 'sites',
			headerName: 'Account on',
			width: 130,
			valueGetter: (_, row) =>
				[row.id && 'Beta', row.has_legacy && 'Main']
					.filter(Boolean)
					.join(', '),
		},
		{
			field: 'created_at',
			headerName: 'Beta since',
			width: 110,
			valueFormatter: formatDate,
		},
		{
			field: 'last_sign_in',
			headerName: 'Beta sign-in',
			width: 110,
			valueFormatter: formatDate,
		},
		{ field: 'questions', headerName: 'Questions', width: 90 },
		{
			field: 'actions',
			headerName: 'Actions',
			width: 310,
			renderCell: ({ row }) => {
				if (row.email === ownEmail) return 'This is you';

				const actions: Action[] = [
					// Only accounts on the new site have a role
					...(row.id
						? [(row.role === 'admin' ? 'user' : 'admin') as Action]
						: []),
					row.blocked_at ? 'unblock' : 'block',
					...(row.signed_in ? ['signOut' as Action] : []),
				];

				return actions.map((action) => (
					<Button
						color={action === 'block' ? 'error' : 'primary'}
						key={action}
						onClick={() => open(row, action)}
						size='small'
					>
						{ACTIONS[action].label}
					</Button>
				));
			},
		},
	];

	const failure = mutations.find((mutation) => mutation.error)?.error;

	return (
		<>
			<AdminHeader title='Users' />
			<PageContainer sx={{ py: 3 }}>
				{error && <Alert severity='error'>{error.message}</Alert>}
				<TextField
					label='Search by email or name'
					onChange={(event) => {
						setSearch(event.target.value);
						setPaginationModel((m) => ({ ...m, page: 0 }));
					}}
					size='small'
					sx={{ mb: 2, minWidth: 300 }}
					value={search}
				/>
				<DataGrid
					autoHeight
					columns={columns}
					disableColumnFilter
					disableColumnSorting
					disableRowSelectionOnClick
					getRowId={(row) => row.email}
					loading={isLoading}
					onPaginationModelChange={setPaginationModel}
					pageSizeOptions={[25, 50, 100]}
					paginationMode='server'
					paginationModel={paginationModel}
					rowCount={data?.total ?? 0}
					rows={data?.rows ?? []}
				/>
				{pending && (
					<Dialog onClose={() => setPending(null)} open>
						<DialogTitle>
							{ACTIONS[pending.action].label}?
						</DialogTitle>
						<DialogContent>
							<DialogContentText>
								{pending.user.email}{' '}
								{ACTIONS[pending.action].explain}
							</DialogContentText>
							{failure && (
								<Alert severity='error'>
									{failure.message}
								</Alert>
							)}
						</DialogContent>
						<DialogActions>
							<Button onClick={() => setPending(null)}>
								Cancel
							</Button>
							<Button
								color={
									pending.action === 'block'
										? 'error'
										: 'primary'
								}
								disabled={mutations.some(
									(mutation) => mutation.isPending,
								)}
								onClick={confirm}
								variant='contained'
							>
								{ACTIONS[pending.action].label}
							</Button>
						</DialogActions>
					</Dialog>
				)}
			</PageContainer>
		</>
	);
}

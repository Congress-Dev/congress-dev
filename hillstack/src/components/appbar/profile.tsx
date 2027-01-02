import AdminPanelSettingsIcon from '@mui/icons-material/AdminPanelSettings';
import LogoutIcon from '@mui/icons-material/Logout';
import TrackChangesIcon from '@mui/icons-material/TrackChanges';
import {
	Avatar,
	Box,
	Button,
	IconButton,
	ListItemIcon,
	ListItemText,
	Menu,
	MenuItem,
	Tooltip,
	Typography,
} from '@mui/material';

import { useRouter } from 'next/navigation';
import { signIn, signOut, useSession } from 'next-auth/react';
import type { MouseEvent } from 'react';
import { useState } from 'react';

export function Profile() {
	const { data: session } = useSession();

	const router = useRouter();

	const adminSettings =
		session?.user && 'role' in session.user && session.user.role === 'admin'
			? [
					{
						title: 'Admin',
						action: () => router.push('/admin'),
						icon: AdminPanelSettingsIcon,
					},
				]
			: [];

	const settings = session
		? [
				{
					title: 'Tracking',
					action: () => router.push('/user/tracking'),
					icon: TrackChangesIcon,
				},
				...adminSettings,
				{ title: 'Logout', action: signOut, icon: LogoutIcon },
			]
		: [];

	const [anchorElUser, setAnchorElUser] = useState<null | HTMLElement>(null);

	const handleOpenUserMenu = (event: MouseEvent<HTMLElement>) => {
		setAnchorElUser(event.currentTarget);
	};

	const handleCloseUserMenu = () => {
		setAnchorElUser(null);
	};

	return (
		<Box
			sx={{
				flexGrow: 1,
				display: 'flex',
				justifyContent: 'flex-end',
			}}
		>
			{session ? (
				<Tooltip title='Account'>
					<IconButton
						aria-label='Account'
						onClick={handleOpenUserMenu}
						sx={{ p: 0, alignSelf: 'center' }}
					>
						<Avatar
							alt={session.user?.name ?? 'User'}
							src={session.user?.image ?? ''}
						/>
					</IconButton>
				</Tooltip>
			) : (
				<Button
					color='inherit'
					onClick={() => signIn('google', { redirect: false })}
					sx={{ alignSelf: 'center' }}
					variant='outlined'
				>
					Sign in
				</Button>
			)}
			<Menu
				anchorEl={anchorElUser}
				anchorOrigin={{
					vertical: 'bottom',
					horizontal: 'right',
				}}
				id='menu-appbar'
				keepMounted
				onClose={handleCloseUserMenu}
				open={Boolean(anchorElUser)}
				transformOrigin={{
					vertical: 'top',
					horizontal: 'right',
				}}
			>
				{settings.map((setting) => (
					<MenuItem
						key={setting.title}
						onClick={() => {
							setting.action();
							handleCloseUserMenu();
						}}
						sx={{ minWidth: '170px' }}
					>
						<ListItemIcon>
							<setting.icon />
						</ListItemIcon>
						<ListItemText>
							<Typography>{setting.title}</Typography>
						</ListItemText>
					</MenuItem>
				))}
			</Menu>
		</Box>
	);
}

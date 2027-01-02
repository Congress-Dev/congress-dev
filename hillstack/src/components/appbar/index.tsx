'use client';

import MenuIcon from '@mui/icons-material/Menu';
import AppBar from '@mui/material/AppBar';
import Box from '@mui/material/Box';
import Drawer from '@mui/material/Drawer';
import IconButton from '@mui/material/IconButton';
import List from '@mui/material/List';
import ListItemButton from '@mui/material/ListItemButton';
import Image from 'next/image';
import Link from 'next/link';
import { usePathname } from 'next/navigation';
import { useState } from 'react';
import { Profile } from '~/components/appbar/profile';
import { PageContainer } from '~/components/ui/page';
import { navigationLinks } from '~/constants/navigation';
import { colors } from '~/theme/tokens';

function Brand() {
	return (
		<Box
			component={Link}
			href='/'
			sx={{
				display: 'flex',
				alignItems: 'center',
				gap: 1.25,
				color: 'inherit',
				textDecoration: 'none',
				fontSize: '1.1875rem',
				whiteSpace: 'nowrap',
				'&:hover': { color: 'inherit' },
			}}
		>
			<Image alt='' height={36} src='/logo.png' width={32} />
			Congress.Dev
		</Box>
	);
}

function ResponsiveAppBar() {
	const pathname = usePathname();
	const [navOpen, setNavOpen] = useState(false);
	const active = (href: string) =>
		pathname === href || pathname.startsWith(`${href}/`);

	return (
		<>
			<Box sx={{ bgcolor: colors.strip, fontSize: '0.8125rem' }}>
				<PageContainer sx={{ py: 0.5 }}>
					Independent project. Not a government website.
				</PageContainer>
			</Box>
			<AppBar position='static'>
				<PageContainer>
					<Box
						sx={{
							display: 'flex',
							alignItems: 'center',
							gap: 3,
							minHeight: 56,
						}}
					>
						<IconButton
							aria-label='Open menu'
							color='inherit'
							onClick={() => setNavOpen(true)}
							sx={{ display: { md: 'none' }, ml: -1, mr: -2 }}
						>
							<MenuIcon />
						</IconButton>
						<Brand />
						<Box
							aria-label='Main'
							component='nav'
							sx={{
								display: { xs: 'none', md: 'flex' },
								alignSelf: 'stretch',
								gap: 2.75,
							}}
						>
							{navigationLinks.map((page) => (
								<Box
									aria-current={
										active(page.href) ? 'page' : undefined
									}
									component={Link}
									href={page.href}
									key={page.href}
									sx={{
										display: 'flex',
										alignItems: 'center',
										color: colors.white,
										textDecoration: 'none',
										fontSize: '0.9375rem',
										fontWeight: active(page.href)
											? 800
											: 500,
										boxShadow: active(page.href)
											? `inset 0 -3px 0 ${colors.goldBright}`
											: 'none',
										'&:hover': {
											color: colors.white,
											textDecoration: 'underline',
										},
									}}
								>
									{page.label}
								</Box>
							))}
						</Box>
						<Profile />
					</Box>
				</PageContainer>
			</AppBar>
			<Drawer onClose={() => setNavOpen(false)} open={navOpen}>
				<List component='nav' sx={{ width: 260 }}>
					{navigationLinks.map((page) => (
						<ListItemButton
							component={Link}
							href={page.href}
							key={page.href}
							onClick={() => setNavOpen(false)}
							selected={active(page.href)}
						>
							{page.label}
						</ListItemButton>
					))}
				</List>
			</Drawer>
		</>
	);
}
export default ResponsiveAppBar;

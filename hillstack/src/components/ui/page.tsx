import { Box, Container, Typography } from '@mui/material';
import type { ReactNode } from 'react';
import { colors, PAGE_WIDTH } from '~/theme/tokens';

/** Keeps content to the width of the page */
export function PageContainer({
	children,
	sx,
}: {
	children: ReactNode;
	sx?: object;
}) {
	return (
		<Container
			maxWidth={false}
			sx={{ maxWidth: PAGE_WIDTH, px: { xs: 2, md: 3 }, ...sx }}
		>
			{children}
		</Container>
	);
}

/**
 * The pale band at the top of every page, holding its one h1. `eyebrow` goes above the
 * title, `actions` beside it, and `children` (tabs, a search box) under it.
 */
export function PageBand({
	title,
	eyebrow,
	description,
	actions,
	children,
}: {
	title: ReactNode;
	eyebrow?: ReactNode;
	description?: ReactNode;
	actions?: ReactNode;
	children?: ReactNode;
}) {
	return (
		<Box component='header' sx={{ bgcolor: colors.band, pt: 3.5 }}>
			<PageContainer>
				{eyebrow && (
					<Box
						sx={{
							display: 'flex',
							flexWrap: 'wrap',
							alignItems: 'center',
							gap: 1.25,
							mb: 1,
							color: colors.muted,
						}}
					>
						{eyebrow}
					</Box>
				)}
				<Box
					sx={{
						display: 'flex',
						flexWrap: 'wrap',
						justifyContent: 'space-between',
						alignItems: 'flex-start',
						gap: 2,
					}}
				>
					<Box sx={{ flex: '1 1 420px', minWidth: 0 }}>
						<Typography variant='h1'>{title}</Typography>
						{description && (
							<Typography
								component='div'
								sx={{ mt: 1, maxWidth: 720 }}
							>
								{description}
							</Typography>
						)}
					</Box>
					{actions}
				</Box>
				<Box sx={{ pt: 2.5, pb: children ? 0 : 1 }}>{children}</Box>
			</PageContainer>
		</Box>
	);
}

/** An h2 with an optional link on its right */
export function SectionHeading({
	title,
	action,
}: {
	title: ReactNode;
	action?: ReactNode;
}) {
	return (
		<Box
			sx={{
				display: 'flex',
				flexWrap: 'wrap',
				justifyContent: 'space-between',
				alignItems: 'baseline',
				gap: 1,
				mb: 2,
			}}
		>
			<Typography variant='h2'>{title}</Typography>
			{action}
		</Box>
	);
}

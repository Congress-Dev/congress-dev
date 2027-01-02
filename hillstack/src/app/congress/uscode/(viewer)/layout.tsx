import { Box } from '@mui/material';
import type { ReactNode } from 'react';
import { PageContainer } from '~/components/ui';
import { USCodeTree } from '~/components/uscode';

/** Keeps the tree as it is while the page next to it changes */
export default function USCodeLayout({ children }: { children: ReactNode }) {
	return (
		<PageContainer
			sx={{ display: 'flex', gap: 3, alignItems: 'flex-start', py: 3 }}
		>
			<Box
				sx={{
					// On a phone, the pages themselves list what is in a chapter
					display: { xs: 'none', md: 'block' },
					width: 340,
					flexShrink: 0,
					position: 'sticky',
					top: 80,
					maxHeight: 'calc(100vh - 100px)',
					overflow: 'auto',
					borderRight: 1,
					borderColor: 'divider',
					pr: 1,
				}}
			>
				<USCodeTree />
			</Box>
			<Box sx={{ flex: 1, minWidth: 0 }}>{children}</Box>
		</PageContainer>
	);
}

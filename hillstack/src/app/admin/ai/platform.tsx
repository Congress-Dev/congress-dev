'use client';

import { Box, Tab, Tabs, Typography } from '@mui/material';
import { useState } from 'react';
import { PageContainer } from '~/components/ui';
import { AdminHeader } from '../nav';
import { Connections } from './connections';
import { Models } from './models';
import { Tasks } from './tasks';
import { TestPrompt } from './test';
import { Usage } from './usage';

export function AiPlatform() {
	const [tab, setTab] = useState(0);

	return (
		<>
			<AdminHeader title='AI' />
			<PageContainer sx={{ py: 3 }}>
				<Tabs
					allowScrollButtonsMobile
					onChange={(_, value: number) => setTab(value)}
					scrollButtons='auto'
					value={tab}
					variant='scrollable'
				>
					<Tab label='Tasks' />
					<Tab label='Models' />
					<Tab label='Usage' />
					<Tab label='Test' />
					<Tab label='Connections' />
				</Tabs>
				<Box sx={{ pt: 2 }}>
					{tab === 0 && <Tasks />}
					{tab === 1 && <Models />}
					{tab === 2 && <Usage />}
					{tab === 3 && <TestPrompt />}
					{tab === 4 && <Connections />}
				</Box>
			</PageContainer>
		</>
	);
}

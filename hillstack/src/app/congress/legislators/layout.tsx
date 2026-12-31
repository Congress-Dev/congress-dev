'use client';

import type { legislationchamber } from 'generated/prisma/enums';
import { CONGRESS_OPTIONS } from '~/constants';
import { OmniSearchProvider } from '~/contexts';
import type { ToolbarFilterOption } from '~/types/components';

const CHAMBERS: ToolbarFilterOption<legislationchamber>[] = [
	{ value: 'House', label: 'House' },
	{ value: 'Senate', label: 'Senate' },
];

const filterConfig = {
	congress: {
		title: 'Session',
		options: CONGRESS_OPTIONS,
		multiSelect: true as const,
	},
	chamber: {
		title: 'Chamber',
		options: CHAMBERS,
		multiSelect: true as const,
	},
};

export type FilterConfigType = typeof filterConfig;

export default function LegislatorSearchLayout({
	children,
}: {
	children: React.ReactNode;
}) {
	return (
		<OmniSearchProvider filterConfig={filterConfig}>
			{children}
		</OmniSearchProvider>
	);
}

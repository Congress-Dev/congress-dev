import Box from '@mui/material/Box';

export { ToolbarFilter } from './filter';

export interface ToolbarProps {
	results: number;
	filters: React.ReactNode;
}

export function Toolbar({ results, filters }: ToolbarProps) {
	return (
		<Box
			sx={{
				display: 'flex',
				flexWrap: 'wrap',
				alignItems: 'center',
				justifyContent: 'space-between',
				gap: 1,
				py: 0.5,
			}}
		>
			<Box aria-live='polite' sx={{ fontWeight: 700 }}>
				{results.toLocaleString('en-US')} results
			</Box>
			<Box sx={{ display: 'flex', flexWrap: 'wrap', gap: 1 }}>
				{filters}
			</Box>
		</Box>
	);
}

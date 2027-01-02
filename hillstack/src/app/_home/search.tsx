import { Box, Button, TextField } from '@mui/material';

/** Goes to the bill list with what was typed. Works without scripts. */
export function HomeSearch() {
	return (
		<Box
			action='/congress/bills'
			component='form'
			role='search'
			sx={{ display: 'flex', flexWrap: 'wrap', gap: 1.25, maxWidth: 720 }}
		>
			<TextField
				name='q'
				placeholder='Search bills by title'
				slotProps={{ htmlInput: { 'aria-label': 'Search bills' } }}
				sx={{ flex: '1 1 260px' }}
				type='search'
			/>
			<Button size='large' type='submit' variant='contained'>
				Search
			</Button>
		</Box>
	);
}

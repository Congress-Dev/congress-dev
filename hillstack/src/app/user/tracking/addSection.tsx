import {
	Button,
	Dialog,
	DialogActions,
	DialogContent,
	DialogTitle,
	TextField,
} from '@mui/material';
import { type FormEvent, useState } from 'react';
import { api } from '~/trpc/react';

export function AddSection({
	open,
	onClose,
}: {
	open: boolean;
	onClose: () => void;
}) {
	const [citation, setCitation] = useState('');
	const utils = api.useUtils();
	const add = api.tracking.addSection.useMutation({
		onSuccess: () => {
			utils.tracking.sections.invalidate();
			utils.user.invalidate();
			close();
		},
	});

	const close = () => {
		setCitation('');
		add.reset();
		onClose();
	};

	const submit = (event: FormEvent) => {
		event.preventDefault();
		add.mutate({ citation });
	};

	const getHelp = () => {
		if (!add.isError)
			return 'Such as 42 U.S.C. 1395 or 42 U.S.C. 1395ww(d)';
		return ['BAD_REQUEST', 'NOT_FOUND'].includes(add.error.data?.code ?? '')
			? add.error.message
			: 'This could not be saved. Please try again.';
	};

	return (
		<Dialog fullWidth maxWidth='xs' onClose={close} open={open}>
			<form onSubmit={submit}>
				<DialogTitle>Track a section</DialogTitle>
				<DialogContent>
					<TextField
						autoFocus
						error={add.isError}
						fullWidth
						helperText={getHelp()}
						label='Citation'
						margin='dense'
						onChange={(event) => setCitation(event.target.value)}
						slotProps={{ htmlInput: { maxLength: 200 } }}
						value={citation}
					/>
				</DialogContent>
				<DialogActions>
					<Button onClick={close}>Cancel</Button>
					<Button
						disabled={!citation.trim() || add.isPending}
						type='submit'
						variant='contained'
					>
						Track
					</Button>
				</DialogActions>
			</form>
		</Dialog>
	);
}

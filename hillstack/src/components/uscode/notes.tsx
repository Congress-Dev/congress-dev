import ExpandMoreIcon from '@mui/icons-material/ExpandMore';
import {
	Accordion,
	AccordionDetails,
	AccordionSummary,
	Box,
	Typography,
} from '@mui/material';

interface NoteRow {
	usc_note_id: number;
	note_type: string;
	heading: string | null;
	content_str: string | null;
}

function Paragraphs({ text }: { text: string | null }) {
	return (
		<Typography
			sx={{ whiteSpace: 'pre-line', overflowWrap: 'anywhere' }}
			variant='body2'
		>
			{text}
		</Typography>
	);
}

/** Source credit, footnotes, and the editorial and statutory notes */
export function USCodeNotes({ notes }: { notes: NoteRow[] }) {
	const credits = notes.filter((note) => note.note_type === 'sourceCredit');
	const footnotes = notes.filter((note) => note.note_type === 'footnote');
	const others = notes.filter(
		(note) => !credits.includes(note) && !footnotes.includes(note),
	);

	return (
		<>
			{credits.map((note) => (
				<Box
					key={note.usc_note_id}
					sx={{ mt: 2, color: 'text.secondary' }}
				>
					<Paragraphs text={note.content_str} />
				</Box>
			))}
			{footnotes.length > 0 && (
				<Box
					sx={{
						mt: 2,
						pt: 1,
						borderTop: 1,
						borderColor: 'divider',
						color: 'text.secondary',
					}}
				>
					{footnotes.map((note) => (
						<Paragraphs
							key={note.usc_note_id}
							text={note.content_str}
						/>
					))}
				</Box>
			)}
			{others.length > 0 && (
				<Box sx={{ mt: 3 }}>
					{others.map((note) =>
						note.content_str ? (
							<Accordion
								disableGutters
								key={note.usc_note_id}
								slotProps={{
									transition: { unmountOnExit: false },
								}}
								variant='outlined'
							>
								<AccordionSummary
									expandIcon={<ExpandMoreIcon />}
								>
									<Typography noWrap variant='body2'>
										{note.heading ??
											note.content_str.slice(0, 200)}
									</Typography>
								</AccordionSummary>
								<AccordionDetails>
									<Paragraphs text={note.content_str} />
								</AccordionDetails>
							</Accordion>
						) : (
							// These only group the notes after them
							<Typography
								key={note.usc_note_id}
								sx={{ pt: 2, pb: 1 }}
								variant='subtitle2'
							>
								{note.heading}
							</Typography>
						),
					)}
				</Box>
			)}
		</>
	);
}

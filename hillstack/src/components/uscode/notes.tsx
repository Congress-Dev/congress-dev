import ExpandMoreIcon from '@mui/icons-material/ExpandMore';
import {
	Accordion,
	AccordionDetails,
	AccordionSummary,
	Box,
	Typography,
} from '@mui/material';
import { USCodeText } from './linkedText';

interface NoteRow {
	usc_note_id: number;
	note_type: string;
	heading: string | null;
	content_str: string | null;
	links: unknown;
}

function Paragraphs({ note, release }: { note: NoteRow; release: string }) {
	return (
		<Typography
			sx={{ whiteSpace: 'pre-line', overflowWrap: 'anywhere' }}
			variant='body2'
		>
			<USCodeText
				links={note.links}
				release={release}
				text={note.content_str}
			/>
		</Typography>
	);
}

/** Source credit, footnotes, and the editorial and statutory notes */
export function USCodeNotes({
	notes,
	release,
}: {
	notes: NoteRow[];
	release: string;
}) {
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
					<Paragraphs note={note} release={release} />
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
							note={note}
							release={release}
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
									// Lets the title shrink, to be cut off with an ellipsis
									sx={{
										'& .MuiAccordionSummary-content': {
											minWidth: 0,
										},
									}}
								>
									<Typography noWrap variant='body2'>
										{note.heading ??
											note.content_str.slice(0, 200)}
									</Typography>
								</AccordionSummary>
								<AccordionDetails>
									<Paragraphs note={note} release={release} />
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

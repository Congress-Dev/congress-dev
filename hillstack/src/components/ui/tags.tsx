import { Box } from '@mui/material';
import { colors, partyColors } from '~/theme/tokens';
import { BILL_STAGES, LAW_STAGE } from '~/utils/billStatus';

export type PartyKey = keyof typeof partyColors;

export function partyKey(party: string | null | undefined): PartyKey {
	if (party?.startsWith('R')) return 'R';
	return party?.startsWith('D') ? 'D' : 'I';
}

/** A legislator's party, always written out as well as colored */
export function PartyTag({
	party,
	label,
}: {
	party: string | null | undefined;
	/** Defaults to the name of the party */
	label?: string;
}) {
	const color = partyColors[partyKey(party)];
	return (
		<Box
			component='span'
			sx={{
				display: 'inline-block',
				px: 0.875,
				py: 0.125,
				borderRadius: '2px',
				bgcolor: color.tint,
				color: color.text,
				fontSize: '0.8125rem',
				fontWeight: 700,
				whiteSpace: 'nowrap',
			}}
		>
			{label ?? party ?? 'Unknown party'}
		</Box>
	);
}

const STAGE_COLORS = [
	colors.muted,
	colors.muted,
	colors.blue,
	colors.goldText,
	colors.law,
];

/** How far a bill has got: five bars and the words for it */
export function StageMeter({
	stage,
	label,
}: {
	/** An index into BILL_STAGES */
	stage: number;
	label?: string;
}) {
	const color = STAGE_COLORS[stage] ?? colors.muted;
	return (
		<Box>
			<Box aria-hidden sx={{ display: 'flex', gap: '3px', mb: 0.5 }}>
				{BILL_STAGES.map((name, index) => (
					<Box
						key={name}
						sx={{
							width: 20,
							height: 6,
							bgcolor: index <= stage ? color : colors.barOff,
						}}
					/>
				))}
			</Box>
			<Box
				component='span'
				sx={{ color, fontSize: '0.875rem', fontWeight: 700 }}
			>
				{label ?? BILL_STAGES[stage]}
			</Box>
		</Box>
	);
}

/** Marks a bill that became law */
export function LawTag({ label = 'Became law' }: { label?: string }) {
	return (
		<Box
			component='span'
			sx={{
				display: 'inline-block',
				px: 1.25,
				py: 0.25,
				borderRadius: '2px',
				bgcolor: colors.law,
				color: colors.white,
				fontSize: '0.875rem',
				fontWeight: 700,
			}}
		>
			{label}
		</Box>
	);
}

export { LAW_STAGE };

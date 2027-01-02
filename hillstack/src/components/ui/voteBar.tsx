import { Box } from '@mui/material';
import { colors, partyColors } from '~/theme/tokens';

export interface VoteSide {
	yea: number;
	nay: number;
}

/** Yes votes, a gap, then no votes, each split by party. Put the numbers next to it. */
export function VoteBar({
	republican,
	democrat,
	independent,
}: {
	republican: VoteSide;
	democrat: VoteSide;
	independent: VoteSide;
}) {
	const parts = [
		{ key: 'R', votes: republican },
		{ key: 'D', votes: democrat },
		{ key: 'I', votes: independent },
	] as const;
	const total = parts.reduce(
		(sum, part) => sum + part.votes.yea + part.votes.nay,
		0,
	);
	if (!total) return null;
	const side = (which: keyof VoteSide) =>
		parts.map((part) =>
			part.votes[which] ? (
				<Box
					key={`${which}${part.key}`}
					sx={{
						width: `${(100 * part.votes[which]) / total}%`,
						bgcolor: partyColors[part.key].solid,
						opacity: which === 'nay' ? 0.45 : 1,
					}}
				/>
			) : null,
		);
	return (
		<Box
			aria-hidden
			sx={{
				display: 'flex',
				gap: '2px',
				height: 16,
				bgcolor: colors.white,
			}}
		>
			{side('yea')}
			<Box sx={{ width: 6, flex: 'none' }} />
			{side('nay')}
		</Box>
	);
}

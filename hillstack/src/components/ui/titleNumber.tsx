import { Box } from '@mui/material';
import { colors, fonts } from '~/theme/tokens';

/** The number of a title of the US Code, as the end of a book. Gold means changed. */
export function TitleNumber({
	number,
	lit = false,
}: {
	number: string;
	lit?: boolean;
}) {
	return (
		<Box
			aria-hidden
			component='span'
			sx={{
				flex: 'none',
				display: 'flex',
				alignItems: 'center',
				justifyContent: 'center',
				width: 46,
				height: 54,
				fontFamily: fonts.heading,
				fontWeight: 700,
				bgcolor: lit ? colors.gold : colors.band,
				borderBottom: `4px solid ${lit ? colors.goldText : colors.spine}`,
				color: colors.ink,
			}}
		>
			{number.replace(/^0/, '')}
		</Box>
	);
}

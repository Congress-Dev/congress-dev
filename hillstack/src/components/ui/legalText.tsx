import { Box, type BoxProps } from '@mui/material';
import { colors, fonts } from '~/theme/tokens';

/** The words of a bill or a law, set apart on warm paper in a serif */
export function LegalText({ sx, ...props }: BoxProps) {
	return (
		<Box
			{...props}
			sx={[
				{
					bgcolor: colors.paperWarm,
					p: { xs: 2, md: 4 },
					fontFamily: fonts.heading,
					fontWeight: 400,
					fontSize: '0.9375rem',
					lineHeight: 1.8,
					overflowWrap: 'anywhere',
				},
				...(Array.isArray(sx) ? sx : [sx]),
			]}
		/>
	);
}

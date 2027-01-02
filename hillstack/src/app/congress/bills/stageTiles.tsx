import { Box, ButtonBase, Typography } from '@mui/material';
import { colors } from '~/theme/tokens';
import { BILL_STAGES } from '~/utils/billStatus';

/** How many bills are at each stage. Choosing one lists only those. */
export function StageTiles({
	counts,
	stage,
	onChange,
}: {
	counts: number[] | undefined;
	stage: number | undefined;
	onChange: (stage: number | undefined) => void;
}) {
	return (
		<Box
			aria-label='Stage'
			role='group'
			sx={{
				display: 'grid',
				gap: 1,
				gridTemplateColumns: {
					xs: '1fr 1fr',
					md: `repeat(${BILL_STAGES.length}, 1fr)`,
				},
				py: 1,
			}}
		>
			{BILL_STAGES.map((label, index) => {
				const chosen = stage === index;
				return (
					<ButtonBase
						aria-pressed={chosen}
						key={label}
						onClick={() => onChange(chosen ? undefined : index)}
						sx={{
							display: 'block',
							textAlign: 'left',
							p: 1.5,
							border: `1px solid ${chosen ? colors.navy : colors.line}`,
							borderBottom: `6px solid ${chosen ? colors.gold : colors.line}`,
							bgcolor: chosen ? colors.band : colors.white,
							'&:hover': { bgcolor: colors.band },
						}}
					>
						<Typography component='span' variant='h2'>
							{counts?.[index]?.toLocaleString('en-US') ?? '–'}
						</Typography>
						<Typography
							component='span'
							sx={{ display: 'block' }}
							variant='body2'
						>
							{label}
						</Typography>
					</ButtonBase>
				);
			})}
		</Box>
	);
}

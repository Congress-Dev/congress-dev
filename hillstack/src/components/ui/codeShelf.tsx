import { Box } from '@mui/material';
import Link from 'next/link';
import { colors } from '~/theme/tokens';

const TITLES = Array.from({ length: 54 }, (_, index) => index + 1);

export interface LitTitle {
	/** How much changed in it */
	count: number;
	/** Said by screen readers and on hover, such as "Title 26: 134 sections" */
	label: string;
	href?: string;
}

/**
 * The 54 titles of the US Code as books on a shelf, with the changed ones in gold. The
 * signature picture of the site. With `scale`, more changes make a taller book.
 */
export function CodeShelf({
	lit,
	height = 240,
	scale = false,
}: {
	lit: Map<number, LitTitle>;
	height?: number;
	scale?: boolean;
}) {
	const most = Math.max(1, ...[...lit.values()].map((title) => title.count));
	return (
		<Box
			aria-label={`Titles of the US Code, ${lit.size} changed`}
			component='ul'
			sx={{
				display: 'flex',
				alignItems: 'flex-end',
				gap: { xs: '1px', md: '3px' },
				height,
				m: 0,
				p: 0,
				listStyle: 'none',
				borderBottom: `10px solid ${colors.navy}`,
			}}
		>
			{TITLES.map((number) => {
				const title = lit.get(number);
				// Unchanged books differ a little in height, like real ones
				let tall = 26 + ((number * 7) % 9);
				if (title) {
					tall = scale ? 46 + 54 * Math.sqrt(title.count / most) : 86;
				} else if (!scale) {
					tall = 56 + ((number * 7) % 11);
				}
				const face = title ? colors.gold : colors.spine;
				const band = title ? colors.spineLabel : colors.spineBand;
				const spine = {
					display: 'flex',
					alignItems: 'flex-end',
					justifyContent: 'center',
					height: '100%',
					pb: 1,
					background: title
						? `linear-gradient(to bottom, ${face} 0 14%, ${band} 14% 24%, ${face} 24% 27%, ${colors.ink} 27% 34%, ${face} 34%)`
						: `linear-gradient(to bottom, ${face} 0 14%, ${band} 14% 24%, ${face} 24%)`,
					color: title ? colors.ink : colors.spineNumber,
					fontSize: '0.75rem',
					fontWeight: title ? 800 : 600,
					textDecoration: 'none',
				};
				const text = (
					<Box
						aria-hidden
						component='span'
						sx={{ display: { xs: 'none', md: 'inline' } }}
					>
						{number}
					</Box>
				);
				return (
					<Box
						aria-hidden={title ? undefined : true}
						component='li'
						key={number}
						sx={{ flex: '1 1 0', minWidth: 0, height: `${tall}%` }}
					>
						{title?.href ? (
							<Box
								aria-label={title.label}
								component={Link}
								href={title.href}
								prefetch={false}
								sx={spine}
								title={title.label}
							>
								{text}
							</Box>
						) : (
							<Box
								aria-label={title?.label}
								role={title ? 'img' : undefined}
								sx={spine}
								title={title?.label}
							>
								{text}
							</Box>
						)}
					</Box>
				);
			})}
		</Box>
	);
}

/** The shelf small enough for a row of a table */
export function ShelfStrip({ titles }: { titles: number[] }) {
	return (
		<Box
			aria-hidden
			sx={{
				display: 'flex',
				alignItems: 'flex-end',
				gap: '1px',
				height: 22,
				width: '100%',
				maxWidth: 200,
			}}
		>
			{TITLES.map((number) => (
				<Box
					key={number}
					sx={{
						flex: '1 1 0',
						height: titles.includes(number) ? '100%' : '55%',
						bgcolor: titles.includes(number)
							? colors.gold
							: colors.barOff,
					}}
				/>
			))}
		</Box>
	);
}

import Avatar from '@mui/material/Avatar';
import Box from '@mui/material/Box';
import Typography from '@mui/material/Typography';
import type { inferRouterOutputs } from '@trpc/server';
import Link from 'next/link';
import { PartyTag } from '~/components/ui';
import { ordinal } from '~/constants';
import type { AppRouter } from '~/server/api/root';
import { colors } from '~/theme/tokens';

type Search = inferRouterOutputs<AppRouter>['legislator']['search'];

export interface LegislatorSearchResultProps {
	legislator: Search['members'][0];
	session: Search['session'];
}

function Count({ value, label }: { value: number; label: string }) {
	return (
		<Box sx={{ minWidth: 92 }}>
			<Typography component='div' variant='h2'>
				{value.toLocaleString('en-US')}
			</Typography>
			<Typography color='textSecondary' component='div' variant='body2'>
				{label}
			</Typography>
		</Box>
	);
}

export function LegislatorSearchResult({
	legislator,
	session,
}: LegislatorSearchResultProps) {
	const { counts, committees } = legislator;
	const district =
		legislator.job === 'Representative' && legislator.district
			? `, ${ordinal(legislator.district)} district`
			: '';

	return (
		<Box
			sx={{
				display: 'flex',
				flexWrap: 'wrap',
				alignItems: 'flex-start',
				columnGap: 2,
				rowGap: 1.5,
				py: 2,
				borderBottom: `1px solid ${colors.line}`,
			}}
		>
			<Avatar
				alt=''
				src={legislator.image_url ?? ''}
				sx={{ width: 64, height: 64 }}
			/>
			<Box sx={{ flex: '1 1 240px', minWidth: 0 }}>
				<Typography component='div' variant='h4'>
					<Link
						href={`/congress/legislators/${legislator.bioguide_id}`}
					>
						{legislator.last_name}, {legislator.first_name}
					</Link>
				</Typography>
				<Box
					sx={{
						display: 'flex',
						flexWrap: 'wrap',
						alignItems: 'center',
						columnGap: 1,
					}}
				>
					<Typography color='textSecondary' variant='body2'>
						{legislator.job}, {legislator.state}
						{district}
					</Typography>
					<PartyTag party={legislator.party} />
				</Box>
				{committees.length > 0 && (
					<Box
						aria-label='Committees'
						component='ul'
						sx={{
							display: 'flex',
							flexWrap: 'wrap',
							gap: 0.75,
							listStyle: 'none',
							m: 0,
							mt: 1,
							p: 0,
						}}
					>
						{committees.map((committee) => (
							<Box
								component='li'
								key={committee.id}
								sx={{
									px: 1,
									py: 0.25,
									fontSize: '0.8125rem',
									bgcolor: colors.band,
									borderLeft: `3px solid ${committee.title ? colors.gold : colors.line}`,
								}}
							>
								<Link
									href={`/congress/committees/${committee.id}`}
								>
									{committee.name.replace(
										/^(House|Senate|Joint) (Select |Special )?Committee on (the )?/,
										'',
									)}
								</Link>
								{committee.title && (
									<strong> · {committee.title}</strong>
								)}
							</Box>
						))}
					</Box>
				)}
			</Box>
			{session !== null &&
				(counts ? (
					<Box sx={{ display: 'flex', flexWrap: 'wrap', gap: 2 }}>
						<Count
							label='bills introduced'
							value={counts.sponsored}
						/>
						{/* Neither is shown at none: cosponsors and the actions of
						    some bills are missing from the data */}
						{counts.cosponsored > 0 && (
							<Count
								label='cosponsored'
								value={counts.cosponsored}
							/>
						)}
						{counts.law > 0 && (
							<Count label='became law' value={counts.law} />
						)}
					</Box>
				) : (
					<Typography color='textSecondary' variant='body2'>
						No bills found in the {ordinal(session)} Congress
					</Typography>
				))}
		</Box>
	);
}

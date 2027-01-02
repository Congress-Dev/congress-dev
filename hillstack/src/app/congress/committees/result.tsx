import Box from '@mui/material/Box';
import Typography from '@mui/material/Typography';
import type { inferRouterOutputs } from '@trpc/server';
import Link from 'next/link';
import type { AppRouter } from '~/server/api/root';
import { colors } from '~/theme/tokens';

export interface CommitteeSearchResultProps {
	committee: inferRouterOutputs<AppRouter>['committee']['search']['committees'][0];
}

export function CommitteeSearchResult({
	committee,
}: CommitteeSearchResultProps) {
	return (
		<Box sx={{ py: 1.5, borderBottom: `1px solid ${colors.line}` }}>
			<Typography component='div' variant='h4'>
				<Link
					href={`/congress/committees/${committee.legislation_committee_id}`}
				>
					{committee.name}
				</Link>
			</Typography>
			<Typography color='textSecondary' variant='body2'>
				{committee.chamber
					? `U.S. ${committee.chamber}`
					: 'Joint or unknown chamber'}
				{committee.congress &&
					`, ${committee.congress.session_number}th Congress`}
			</Typography>
		</Box>
	);
}

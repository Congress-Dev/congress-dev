import Avatar from '@mui/material/Avatar';
import Box from '@mui/material/Box';
import Typography from '@mui/material/Typography';
import type { inferRouterOutputs } from '@trpc/server';
import Link from 'next/link';
import { PartyTag } from '~/components/ui';
import type { AppRouter } from '~/server/api/root';
import { colors } from '~/theme/tokens';

export interface LegislatorSearchResultProps {
	legislator: inferRouterOutputs<AppRouter>['legislator']['search']['members'][0];
}

export function LegislatorSearchResult({
	legislator,
}: LegislatorSearchResultProps) {
	return (
		<Box
			sx={{
				display: 'flex',
				flexWrap: 'wrap',
				alignItems: 'center',
				gap: 2,
				py: 1.5,
				borderBottom: `1px solid ${colors.line}`,
			}}
		>
			<Avatar
				alt=''
				src={legislator.image_url ?? ''}
				sx={{ width: 56, height: 56 }}
			/>
			<Box sx={{ flex: '1 1 220px', minWidth: 0 }}>
				<Typography component='div' variant='h4'>
					<Link
						href={`/congress/legislators/${legislator.bioguide_id}`}
					>
						{legislator.last_name}, {legislator.first_name}
					</Link>
				</Typography>
				<Typography color='textSecondary' variant='body2'>
					{legislator.job}, {legislator.state}
				</Typography>
			</Box>
			<PartyTag party={legislator.party} />
		</Box>
	);
}

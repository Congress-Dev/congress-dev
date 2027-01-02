import Avatar from '@mui/material/Avatar';
import Box from '@mui/material/Box';
import Chip from '@mui/material/Chip';
import Paper from '@mui/material/Paper';
import Tooltip from '@mui/material/Tooltip';
import Typography from '@mui/material/Typography';
import type { inferRouterOutputs } from '@trpc/server';
import Link from 'next/link';
import type { AppRouter } from '~/server/api/root';

type GranuleOutput =
	inferRouterOutputs<AppRouter>['congressionalRecord']['getGranule'];
type SpeechType = GranuleOutput['crec_speech'][number];

export function SpeechCard({ speech }: { speech: SpeechType }) {
	const legislator = speech.legislator;
	const speakerName = legislator
		? `${legislator.first_name ?? ''} ${legislator.last_name ?? ''}`.trim()
		: speech.speaker_raw || 'Unknown Speaker';

	return (
		<Paper sx={{ p: 2, mb: 2 }} variant='outlined'>
			<Box
				sx={{
					display: 'flex',
					alignItems: 'center',
					gap: 1.5,
					mb: 1.5,
				}}
			>
				<Avatar
					alt=''
					src={legislator?.image_url ?? ''}
					sx={{ width: 36, height: 36 }}
				>
					{speakerName[0] ?? '?'}
				</Avatar>

				<Box sx={{ flex: 1 }}>
					{speech.legislator_bioguide_id ? (
						<Link
							href={`/congress/legislators/${speech.legislator_bioguide_id}`}
						>
							<Typography fontWeight='bold' variant='subtitle2'>
								{speakerName}
							</Typography>
						</Link>
					) : (
						<Typography fontWeight='bold' variant='subtitle2'>
							{speakerName}
						</Typography>
					)}
					{legislator && (
						<Typography color='text.secondary' variant='caption'>
							{legislator.party ?? ''} - {legislator.state ?? ''}
						</Typography>
					)}
				</Box>

				{speech.word_count != null && (
					<Chip
						label={`${speech.word_count.toLocaleString()} words`}
						size='small'
						variant='outlined'
					/>
				)}
			</Box>

			<Typography
				sx={{ whiteSpace: 'pre-wrap', lineHeight: 1.7 }}
				variant='body2'
			>
				{speech.content_text}
			</Typography>

			{speech.crec_bill_reference.length > 0 && (
				<Box
					sx={{
						display: 'flex',
						flexWrap: 'wrap',
						gap: 0.5,
						mt: 1.5,
					}}
				>
					{speech.crec_bill_reference.map((ref) => (
						<Tooltip
							arrow
							key={ref.crec_bill_reference_id}
							title={
								ref.legislation?.title ??
								'Bill not found in database'
							}
						>
							{ref.legislation_id ? (
								<Chip
									clickable
									color='primary'
									component={Link}
									href={`/congress/bills/${ref.legislation_id}/overview`}
									label={ref.cite_text}
									size='small'
									variant='outlined'
								/>
							) : (
								<Chip
									label={ref.cite_text}
									size='small'
									variant='outlined'
								/>
							)}
						</Tooltip>
					))}
				</Box>
			)}
		</Paper>
	);
}

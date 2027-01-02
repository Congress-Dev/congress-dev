'use client';

import Box from '@mui/material/Box';
import Chip from '@mui/material/Chip';
import List from '@mui/material/List';
import ListItem from '@mui/material/ListItem';
import ListItemButton from '@mui/material/ListItemButton';
import Typography from '@mui/material/Typography';
import Link from 'next/link';
import { SectionHeading } from '~/components/ui';
import { api } from '~/trpc/react';

export function LegislatorSpeakingStats({
	bioguideId,
}: {
	bioguideId: string;
}) {
	const { data, isLoading } =
		api.congressionalRecord.legislatorStats.useQuery({
			bioguideId,
		});

	if (isLoading || !data || data.speechCount === 0) {
		return null;
	}

	return (
		<Box>
			<SectionHeading title='In the Congressional Record' />
			<Typography sx={{ mb: 1.5 }}>
				{data.speechCount.toLocaleString('en-US')} speeches,{' '}
				{data.totalWords.toLocaleString('en-US')} words
			</Typography>

			{data.recentSpeeches.length > 0 && (
				<>
					<List dense disablePadding>
						{data.recentSpeeches.map((speech) => {
							const granule = speech.crec_granule;
							const issueDate = granule?.crec_issue?.issue_date;
							const dateStr = issueDate
								? new Date(issueDate).toLocaleDateString(
										'en-US',
										{
											month: 'short',
											day: 'numeric',
											year: 'numeric',
											timeZone: 'UTC',
										},
									)
								: '';

							return (
								<ListItem
									disablePadding
									key={speech.crec_speech_id}
								>
									<ListItemButton
										component={Link}
										href={`/congress/record/${granule?.crec_issue_id}/${granule?.crec_granule_id}`}
									>
										<Box sx={{ width: '100%' }}>
											<Box
												sx={{
													display: 'flex',
													justifyContent:
														'space-between',
													alignItems: 'center',
												}}
											>
												<Typography
													sx={{
														display: '-webkit-box',
														WebkitLineClamp: 1,
														WebkitBoxOrient:
															'vertical',
														overflow: 'hidden',
														flex: 1,
													}}
													variant='body2'
												>
													{granule?.title ?? 'Speech'}
												</Typography>
												<Chip
													label={dateStr}
													size='small'
													sx={{
														ml: 1,
														flexShrink: 0,
													}}
													variant='outlined'
												/>
											</Box>
											<Typography
												color='text.secondary'
												variant='caption'
											>
												{speech.word_count?.toLocaleString()}{' '}
												words
											</Typography>
										</Box>
									</ListItemButton>
								</ListItem>
							);
						})}
					</List>
				</>
			)}
		</Box>
	);
}

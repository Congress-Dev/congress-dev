'use client';

import {
	Avatar,
	Box,
	Skeleton,
	Table,
	TableBody,
	TableCell,
	TableHead,
	TableRow,
	Typography,
} from '@mui/material';
import Link from 'next/link';
import { PageBand, PageContainer, PartyTag } from '~/components/ui';
import { api } from '~/trpc/react';

const number = (value: number) => value.toLocaleString('en-US');

export default function SpeakerStatsPage() {
	const { data, isLoading } = api.congressionalRecord.speakerStats.useQuery({
		limit: 50,
		page: 1,
	});

	return (
		<>
			<PageBand
				description='Legislators with the most words in the Congressional Record.'
				eyebrow={
					<Link href='/congress/record'>Congressional Record</Link>
				}
				title='Who spoke most'
			/>
			<PageContainer sx={{ py: 3 }}>
				<Box sx={{ overflowX: 'auto' }}>
					<Table>
						<TableHead>
							<TableRow>
								<TableCell>Rank</TableCell>
								<TableCell>Legislator</TableCell>
								<TableCell>Party</TableCell>
								<TableCell>State</TableCell>
								<TableCell align='right'>Words</TableCell>
								<TableCell align='right'>Speeches</TableCell>
								<TableCell align='right'>
									Words per speech
								</TableCell>
							</TableRow>
						</TableHead>
						<TableBody>
							{isLoading &&
								Array.from({ length: 10 }, (_, i) => (
									<TableRow key={`skeleton-${i}`}>
										<TableCell colSpan={7}>
											<Skeleton />
										</TableCell>
									</TableRow>
								))}
							{data?.speakers?.map((speaker, i) => (
								<TableRow hover key={speaker.bioguide_id}>
									<TableCell>{i + 1}</TableCell>
									<TableCell>
										<Box
											sx={{
												display: 'flex',
												alignItems: 'center',
												gap: 1,
											}}
										>
											<Avatar
												alt=''
												src={speaker.image_url ?? ''}
												sx={{ width: 32, height: 32 }}
											/>
											<Link
												href={`/congress/legislators/${speaker.bioguide_id}`}
											>
												{speaker.first_name}{' '}
												{speaker.last_name}
											</Link>
										</Box>
									</TableCell>
									<TableCell>
										<PartyTag party={speaker.party} />
									</TableCell>
									<TableCell>
										{speaker.state ?? '-'}
									</TableCell>
									<TableCell align='right'>
										{number(speaker.total_words)}
									</TableCell>
									<TableCell align='right'>
										{number(speaker.speech_count)}
									</TableCell>
									<TableCell align='right'>
										{speaker.speech_count
											? number(
													Math.round(
														speaker.total_words /
															speaker.speech_count,
													),
												)
											: '-'}
									</TableCell>
								</TableRow>
							))}
						</TableBody>
					</Table>
				</Box>
				{!isLoading && data?.speakers?.length === 0 && (
					<Typography sx={{ mt: 2 }}>
						There are no speeches to count yet.
					</Typography>
				)}
			</PageContainer>
		</>
	);
}

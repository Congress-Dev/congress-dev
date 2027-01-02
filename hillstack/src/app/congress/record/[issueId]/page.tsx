import { Alert, Box, Typography } from '@mui/material';
import Link from 'next/link';
import { PageBand, PageContainer, SectionHeading } from '~/components/ui';
import { colors } from '~/theme/tokens';
import { api, HydrateClient } from '~/trpc/server';
import { formatRecordDate, sectionName } from '~/utils/record';

const SECTIONS = ['Senate', 'House', 'Extensions', 'DailyDigest'] as const;

export default async function IssuePage({
	params,
}: {
	params: Promise<{ issueId: string }>;
}) {
	const { issueId } = await params;
	const issue = await api.congressionalRecord.getIssue({
		issueId: Number(issueId),
	});

	return (
		<HydrateClient>
			<PageBand
				eyebrow={
					<Link href='/congress/record'>Congressional Record</Link>
				}
				title={formatRecordDate(issue.issue_date)}
			/>
			<PageContainer sx={{ py: 4 }}>
				{issue.crec_summary.length > 0 && (
					<Alert icon={false} severity='info' sx={{ mb: 4 }}>
						<strong>AI summary</strong>
						{issue.crec_summary.map((summary, i) => (
							<Typography key={`summary-${i}`} variant='body2'>
								{summary.summary}
							</Typography>
						))}
					</Alert>
				)}
				<Box
					sx={{
						display: 'grid',
						gap: 6,
						gridTemplateColumns: { xs: '1fr', md: '1fr 1fr' },
						alignItems: 'start',
					}}
				>
					{SECTIONS.map((section) => {
						const granules = issue.crec_granule.filter(
							(granule) => granule.section === section,
						);
						if (!granules.length) return null;
						return (
							<Box key={section} sx={{ minWidth: 0 }}>
								<SectionHeading title={sectionName(section)} />
								{granules.map((granule) => (
									<Box
										key={granule.crec_granule_id}
										sx={{
											py: 1.5,
											borderTop: `1px solid ${colors.line}`,
										}}
									>
										<Link
											href={`/congress/record/${issueId}/${granule.crec_granule_id}`}
										>
											{granule.title || 'Untitled'}
										</Link>
										<Typography
											color='textSecondary'
											variant='body2'
										>
											{granule.page_start &&
												`Pages ${granule.page_start}${granule.page_end && granule.page_end !== granule.page_start ? `–${granule.page_end}` : ''} · `}
											{granule._count.crec_speech}{' '}
											{granule._count.crec_speech === 1
												? 'speech'
												: 'speeches'}
										</Typography>
										{granule.crec_summary[0]?.summary && (
											<Typography
												sx={{
													display: '-webkit-box',
													WebkitBoxOrient: 'vertical',
													WebkitLineClamp: 2,
													overflow: 'hidden',
												}}
												variant='body2'
											>
												{
													granule.crec_summary[0]
														.summary
												}
											</Typography>
										)}
									</Box>
								))}
							</Box>
						);
					})}
				</Box>
			</PageContainer>
		</HydrateClient>
	);
}

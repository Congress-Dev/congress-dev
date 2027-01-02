'use client';

import { Box, Skeleton, Typography } from '@mui/material';
import Link from 'next/link';
import { PageBand, PageContainer } from '~/components/ui';
import { colors } from '~/theme/tokens';
import { api } from '~/trpc/react';
import { formatRecordDate, sectionName } from '~/utils/record';

export default function CongressionalRecordPage() {
	const { data, isLoading } = api.congressionalRecord.list.useQuery({
		page: 1,
		pageSize: 30,
	});

	return (
		<>
			<PageBand
				actions={
					<Link href='/congress/record/stats'>Who spoke most</Link>
				}
				description='Daily transcripts of the debates, speeches and proceedings of Congress.'
				title='Congressional Record'
			/>
			<PageContainer sx={{ py: 3 }}>
				{isLoading &&
					Array.from({ length: 10 }, (_, i) => (
						<Skeleton height={60} key={`skeleton-${i}`} />
					))}
				{data?.issues?.map((issue) => {
					const counts: Record<string, number> = {};
					for (const granule of issue.crec_granule) {
						const section = sectionName(granule.section);
						counts[section] = (counts[section] ?? 0) + 1;
					}
					return (
						<Box
							key={issue.crec_issue_id}
							sx={{
								py: 1.5,
								borderBottom: `1px solid ${colors.line}`,
							}}
						>
							<Typography component='h2' variant='h4'>
								<Link
									href={`/congress/record/${issue.crec_issue_id}`}
								>
									{formatRecordDate(issue.issue_date)}
								</Link>
							</Typography>
							<Typography color='textSecondary' variant='body2'>
								{Object.entries(counts)
									.map(
										([section, count]) =>
											`${section}: ${count}`,
									)
									.join(' · ')}
							</Typography>
						</Box>
					);
				})}
				{data?.issues?.length === 0 && (
					<Typography>
						No issues of the Congressional Record were found.
					</Typography>
				)}
			</PageContainer>
		</>
	);
}

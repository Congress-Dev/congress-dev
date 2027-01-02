import { Alert, Typography } from '@mui/material';
import Link from 'next/link';
import { SpeechCard } from '~/components/record/SpeechCard';
import { PageBand, PageContainer, SectionHeading } from '~/components/ui';
import { api, HydrateClient } from '~/trpc/server';
import { sectionName } from '~/utils/record';

export default async function GranulePage({
	params,
}: {
	params: Promise<{ issueId: string; granuleId: string }>;
}) {
	const { issueId, granuleId } = await params;
	const granule = await api.congressionalRecord.getGranule({
		granuleId: Number(granuleId),
	});
	const summary = granule.crec_summary[0]?.summary;

	return (
		<HydrateClient>
			<PageBand
				description={[
					granule.section && sectionName(granule.section),
					granule.page_start &&
						`pages ${granule.page_start}${granule.page_end && granule.page_end !== granule.page_start ? `–${granule.page_end}` : ''}`,
				]
					.filter(Boolean)
					.join(', ')}
				eyebrow={
					<>
						<Link href='/congress/record'>
							Congressional Record
						</Link>
						<Link href={`/congress/record/${issueId}`}>
							This day
						</Link>
					</>
				}
				title={granule.title || 'Congressional Record entry'}
			/>
			<PageContainer sx={{ py: 4 }}>
				{summary && (
					<Alert icon={false} severity='info' sx={{ mb: 4 }}>
						<strong>AI summary</strong>
						<Typography variant='body2'>{summary}</Typography>
					</Alert>
				)}
				<SectionHeading title='Transcript' />
				{granule.crec_speech.map((speech) => (
					<SpeechCard key={speech.crec_speech_id} speech={speech} />
				))}
				{granule.crec_speech.length === 0 && (
					<Typography color='textSecondary'>
						There are no speeches in this entry.
					</Typography>
				)}
			</PageContainer>
		</HydrateClient>
	);
}

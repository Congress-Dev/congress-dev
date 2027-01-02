import { Box, Typography } from '@mui/material';
import type { Params } from 'next/dist/server/request/params';
import Link from 'next/link';
import {
	BillRows,
	PageBand,
	PageContainer,
	SectionHeading,
} from '~/components/ui';
import { colors } from '~/theme/tokens';
import { api, HydrateClient } from '~/trpc/server';

export default async function CommitteePage({
	params,
}: {
	params: Promise<Params>;
}) {
	const { committeeId } = await params;
	const data = await api.committee.get({
		id: Number(committeeId),
	});

	const sidebarCommittee = data.legislation_committee ?? data;

	const parent = data.legislation_committee;
	const subcommittee = (committee: {
		legislation_committee_id: number;
		name: string | null;
	}) => (
		<Box
			key={committee.legislation_committee_id}
			sx={{ py: 1.5, borderTop: `1px solid ${colors.line}` }}
		>
			<Link
				href={`/congress/committees/${committee.legislation_committee_id}`}
			>
				{committee.name}
			</Link>
		</Box>
	);

	return (
		<HydrateClient>
			<PageBand
				description={
					data.parent_id &&
					`Subcommittee of the ${sidebarCommittee.name}`
				}
				eyebrow={data.chamber && `U.S. ${data.chamber}`}
				title={data.name}
			/>
			<PageContainer sx={{ py: 4 }}>
				<Box
					sx={{
						display: 'grid',
						gap: 6,
						gridTemplateColumns: { xs: '1fr', md: '3fr 2fr' },
					}}
				>
					<Box sx={{ minWidth: 0 }}>
						<SectionHeading title='Recent legislation' />
						<BillRows bills={data.legislation} />
					</Box>
					<Box sx={{ minWidth: 0, overflowWrap: 'anywhere' }}>
						{sidebarCommittee.jurisdiction && (
							<Box sx={{ mb: 4 }}>
								<SectionHeading title='Jurisdiction' />
								<Typography>
									{sidebarCommittee.jurisdiction}
								</Typography>
							</Box>
						)}
						{(sidebarCommittee.url ||
							sidebarCommittee.address ||
							sidebarCommittee.phone ||
							sidebarCommittee.youtube_id) && (
							<Box sx={{ mb: 4 }}>
								<SectionHeading title='Contact' />
								{sidebarCommittee.url && (
									<Box sx={{ py: 0.5 }}>
										<a
											href={sidebarCommittee.url}
											rel='noreferrer'
											target='_blank'
										>
											{sidebarCommittee.url}
										</a>
									</Box>
								)}
								{sidebarCommittee.address && (
									<Box sx={{ py: 0.5 }}>
										{sidebarCommittee.address}
									</Box>
								)}
								{sidebarCommittee.phone && (
									<Box sx={{ py: 0.5 }}>
										<a
											href={`tel:${sidebarCommittee.phone}`}
										>
											{sidebarCommittee.phone}
										</a>
									</Box>
								)}
								{sidebarCommittee.youtube_id && (
									<Box sx={{ py: 0.5 }}>
										<a
											href={`https://youtube.com/channel/${sidebarCommittee.youtube_id}`}
											rel='noreferrer'
											target='_blank'
										>
											YouTube channel
										</a>
									</Box>
								)}
							</Box>
						)}
						{parent && (
							<Box sx={{ mb: 4 }}>
								<SectionHeading title='Parent committee' />
								{subcommittee(parent)}
							</Box>
						)}
						{data.subcommittees.length > 0 && (
							<Box sx={{ mb: 4 }}>
								<SectionHeading title='Subcommittees' />
								{data.subcommittees.map(subcommittee)}
							</Box>
						)}
					</Box>
				</Box>
			</PageContainer>
		</HydrateClient>
	);
}

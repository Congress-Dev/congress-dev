'use client';

import ExpandMoreIcon from '@mui/icons-material/ExpandMore';
import {
	Accordion,
	AccordionDetails,
	AccordionSummary,
	Box,
	Chip,
	Skeleton,
	Typography,
} from '@mui/material';
import type { amendmentstatus } from 'generated/prisma/enums';
import { useParams } from 'next/navigation';
import { useState } from 'react';
import { AmendmentList } from '~/app/congress/bills/[billId]/amendments/list';
import {
	AmendmentStatusLabel,
	decidedStatuses,
	undecidedStatuses,
} from '~/enums';
import { api } from '~/trpc/react';

export default function BillAmendmentsPage() {
	const params = useParams();
	const legislationId = Number(params.billId);
	const [filter, setFilter] = useState<amendmentstatus[] | null>(null);

	const {
		data: counts,
		isLoading,
		isError,
	} = api.amendment.counts.useQuery({ legislationId });

	if (isLoading) {
		return <Skeleton height={120} />;
	}

	if (isError || !counts) {
		return (
			<Typography color='text.secondary' sx={{ p: 3 }} textAlign='center'>
				The amendments could not be loaded. Try again later.
			</Typography>
		);
	}

	const count = (statuses: amendmentstatus[]) =>
		statuses.reduce((sum, status) => sum + (counts[status] ?? 0), 0);

	const decided = count(decidedStatuses);
	const undecided = count(undecidedStatuses);

	if (!decided && !undecided) {
		return (
			<Typography color='text.secondary' sx={{ p: 3 }} textAlign='center'>
				No amendments to this bill were found.
			</Typography>
		);
	}

	const filters = [
		{ label: 'All', statuses: null, total: decided + undecided },
		...decidedStatuses.map((status) => ({
			label: AmendmentStatusLabel[status],
			statuses: [status],
			total: count([status]),
		})),
		{
			label: 'No outcome',
			statuses: undecidedStatuses,
			total: undecided,
		},
	].filter(({ total }) => total > 0);

	return (
		<>
			<Box sx={{ display: 'flex', flexWrap: 'wrap', gap: 1, mb: 1 }}>
				{filters.map(({ label, statuses, total }) => {
					const selected = String(filter) === String(statuses);

					return (
						<Chip
							aria-pressed={selected}
							color={selected ? 'primary' : 'default'}
							key={label}
							label={`${label} ${total.toLocaleString()}`}
							onClick={() => setFilter(statuses)}
							size='small'
							variant={selected ? 'filled' : 'outlined'}
						/>
					);
				})}
			</Box>
			{filter ? (
				<AmendmentList
					key={String(filter)}
					legislationId={legislationId}
					statuses={filter}
					total={count(filter)}
				/>
			) : (
				<>
					{decided > 0 && (
						<AmendmentList
							legislationId={legislationId}
							statuses={decidedStatuses}
							total={decided}
						/>
					)}
					{undecided > 0 && (
						<Accordion
							defaultExpanded={!decided}
							disableGutters
							elevation={0}
							slotProps={{ transition: { unmountOnExit: true } }}
							sx={{
								border: 'none',
								'&::before': { display: 'none' },
							}}
						>
							<AccordionSummary
								expandIcon={<ExpandMoreIcon />}
								sx={{ px: 0 }}
							>
								<Typography variant='subtitle2'>
									{`No recorded outcome (${undecided.toLocaleString()})`}
								</Typography>
							</AccordionSummary>
							<AccordionDetails sx={{ p: 0 }}>
								<AmendmentList
									legislationId={legislationId}
									statuses={undecidedStatuses}
									total={undecided}
								/>
							</AccordionDetails>
						</Accordion>
					)}
				</>
			)}
		</>
	);
}

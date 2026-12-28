'use client';

import { Box, Pagination, Skeleton, Typography } from '@mui/material';
import { keepPreviousData } from '@tanstack/react-query';
import type { amendmentstatus } from 'generated/prisma/enums';
import { useState } from 'react';
import { AmendmentRow } from '~/app/congress/bills/[billId]/amendments/row';
import { api } from '~/trpc/react';

const PAGE_SIZE = 25;

export function AmendmentList({
	legislationId,
	statuses,
	total,
}: {
	legislationId: number;
	statuses: amendmentstatus[];
	total: number;
}) {
	const [page, setPage] = useState(1);
	const { data, isError, isPlaceholderData } = api.amendment.list.useQuery(
		{ legislationId, statuses, page, pageSize: PAGE_SIZE },
		{ placeholderData: keepPreviousData },
	);

	if (isError) {
		return (
			<Typography color='text.secondary' sx={{ py: 2 }}>
				These amendments could not be loaded. Try again later.
			</Typography>
		);
	}

	if (!data) {
		return <Skeleton height={120} />;
	}

	return (
		<>
			<Box sx={{ opacity: isPlaceholderData ? 0.5 : 1 }}>
				{data.map((amendment) => (
					<AmendmentRow
						amendment={amendment}
						key={amendment.legislation_amendment_id}
					/>
				))}
			</Box>
			{total > PAGE_SIZE && (
				<Pagination
					count={Math.ceil(total / PAGE_SIZE)}
					onChange={(_, value) => setPage(value)}
					page={page}
					sx={{
						mt: 2,
						'& .MuiPagination-ul': { justifyContent: 'center' },
					}}
				/>
			)}
		</>
	);
}

'use client';

import { ToggleButton, ToggleButtonGroup, Typography } from '@mui/material';
import { keepPreviousData } from '@tanstack/react-query';
import { useEffect, useState } from 'react';
import { OmniSearch } from '~/components/search';
import { ordinal } from '~/constants';
import { useOmniSearchContext, useOmniSearchQuery } from '~/contexts';
import { api } from '~/trpc/react';
import type { FilterConfigType } from './layout';
import { LegislatorSearchResult } from './result';

export default function LegislatorSearch() {
	const parameters = useOmniSearchQuery<FilterConfigType>();

	const { setPage } = useOmniSearchContext();
	const [sort, setSort] = useState<'bills' | 'name'>('bills');

	// A new search starts at its first page
	const search = JSON.stringify([
		parameters.query,
		parameters.congress,
		parameters.chamber,
		sort,
	]);
	// biome-ignore lint/correctness/useExhaustiveDependencies: runs when the search changes
	useEffect(() => setPage(1), [search, setPage]);

	const { data, isLoading } = api.legislator.search.useQuery(
		{ ...parameters, sort },
		{ placeholderData: keepPreviousData },
	);

	return (
		<OmniSearch
			controls={
				<ToggleButtonGroup
					aria-label='Order'
					exclusive
					onChange={(_, value) => value && setSort(value)}
					size='small'
					value={sort}
				>
					<ToggleButton value='bills'>Most bills</ToggleButton>
					<ToggleButton value='name'>Name</ToggleButton>
				</ToggleButtonGroup>
			}
			isLoading={isLoading}
			results={data?.totalResults ?? 0}
			summary={
				data?.session != null && (
					<Typography color='textSecondary' sx={{ pt: 2 }}>
						Bills are those of the {ordinal(data.session)} Congress.
						Committees are the current ones.
					</Typography>
				)
			}
			title='Legislators'
		>
			{data?.members?.map((legislator) => (
				<LegislatorSearchResult
					key={legislator.bioguide_id}
					legislator={legislator}
					session={data.session}
				/>
			))}
		</OmniSearch>
	);
}

'use client';

import { ToggleButton, ToggleButtonGroup } from '@mui/material';
import { keepPreviousData } from '@tanstack/react-query';
import { useEffect, useState } from 'react';
import type { FilterConfigType } from '~/app/congress/bills/layout';
import { OmniSearch } from '~/components/search';
import { useOmniSearchContext, useOmniSearchQuery } from '~/contexts';
import { api } from '~/trpc/react';
import { BILL_COLUMNS, BillSearchResult } from './result';
import { StageTiles } from './stageTiles';

export default function BillSearch() {
	const parameters = useOmniSearchQuery<FilterConfigType>();
	const { setQuery, setPage } = useOmniSearchContext();
	const [stage, setStage] = useState<number>();
	const [sort, setSort] = useState<'activity' | 'number'>('activity');

	// A new search starts at its first page
	const search = JSON.stringify([
		parameters.query,
		parameters.congress,
		parameters.chamber,
		stage,
		sort,
	]);
	// biome-ignore lint/correctness/useExhaustiveDependencies: runs when the search changes
	useEffect(() => setPage(1), [search, setPage]);

	// The search box of the home page sends what was typed as ?q=
	useEffect(() => {
		const query = new URLSearchParams(window.location.search).get('q');
		if (query) setQuery(query);
	}, [setQuery]);

	const { data, isFetching } = api.bill.search.useQuery(
		{ ...parameters, stage, sort },
		{ placeholderData: keepPreviousData, retry: 0 },
	);

	return (
		<OmniSearch
			columns={BILL_COLUMNS}
			controls={
				<ToggleButtonGroup
					aria-label='Order'
					exclusive
					onChange={(_, value) => value && setSort(value)}
					size='small'
					value={sort}
				>
					<ToggleButton value='activity'>
						Latest activity
					</ToggleButton>
					<ToggleButton value='number'>Bill number</ToggleButton>
				</ToggleButtonGroup>
			}
			isLoading={isFetching}
			results={data?.totalResults ?? 0}
			summary={
				<StageTiles
					counts={data?.stageCounts}
					onChange={setStage}
					stage={stage}
				/>
			}
			title='Bills'
		>
			{data?.legislation?.map((bill) => (
				<BillSearchResult bill={bill} key={bill.legislation_id} />
			))}
		</OmniSearch>
	);
}

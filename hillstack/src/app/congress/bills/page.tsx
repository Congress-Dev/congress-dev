'use client';

import { keepPreviousData } from '@tanstack/react-query';
import { useEffect } from 'react';
import type { FilterConfigType } from '~/app/congress/bills/layout';
import { OmniSearch } from '~/components/search';
import { useOmniSearchContext, useOmniSearchQuery } from '~/contexts';
import { api } from '~/trpc/react';
import { BILL_COLUMNS, BillSearchResult } from './result';

export default function BillSearch() {
	const parameters = useOmniSearchQuery<FilterConfigType>();
	const { setQuery } = useOmniSearchContext();

	// The search box of the home page sends what was typed as ?q=
	useEffect(() => {
		const query = new URLSearchParams(window.location.search).get('q');
		if (query) setQuery(query);
	}, [setQuery]);

	const { data, isFetching } = api.bill.search.useQuery(parameters, {
		placeholderData: keepPreviousData,
		retry: 0,
	});

	return (
		<OmniSearch
			columns={BILL_COLUMNS}
			isLoading={isFetching}
			results={data?.totalResults ?? 0}
			title='Bills'
		>
			{data?.legislation?.map((bill) => (
				<BillSearchResult bill={bill} key={bill.legislation_id} />
			))}
		</OmniSearch>
	);
}

'use client';

import { Box, LinearProgress, Pagination, Typography } from '@mui/material';
import type React from 'react';
import { Children } from 'react';
import { Toolbar } from '~/components/toolbar';
import { PageBand, PageContainer } from '~/components/ui';
import { useOmniSearchContext } from '~/contexts';
import { colors } from '~/theme/tokens';
import { OmniSearchBox } from './omniSearchBox';

export interface OmniSearchProps {
	title: string;
	results: number;
	isLoading: boolean;
	/** With column names the children are table rows, without they are blocks */
	columns?: { label: string; width: string }[];
	/** Between the search box and the number of results, such as filters by count */
	summary?: React.ReactNode;
	/** Beside the filters */
	controls?: React.ReactNode;
	children: React.ReactNode;
}

/** A page that searches a list: the band with the search box, filters, and results */
export function OmniSearch({
	title,
	results,
	isLoading,
	columns,
	summary,
	controls,
	children,
}: OmniSearchProps) {
	const {
		page,
		setPage,
		pageSize,
		query,
		setQuery,
		filters,
		tags,
		removeTag,
	} = useOmniSearchContext();
	const empty = Children.count(children) === 0;

	return (
		<>
			<PageBand title={title}>
				<Box sx={{ pb: 3 }}>
					<OmniSearchBox
						onQueryChange={setQuery}
						onRemoveTag={removeTag}
						query={query}
						tags={tags}
					/>
				</Box>
			</PageBand>
			<PageContainer sx={{ py: 2 }}>
				{summary}
				<Toolbar
					filters={
						<>
							{controls}
							{filters}
						</>
					}
					results={results}
				/>
				<Box sx={{ height: 4 }}>{isLoading && <LinearProgress />}</Box>
				{empty ? (
					<Box sx={{ py: 6, textAlign: 'center' }}>
						<Typography variant='h2'>
							{isLoading ? 'Searching…' : 'No results'}
						</Typography>
						{!isLoading && (
							<Typography color='textSecondary' sx={{ mt: 1 }}>
								Try fewer words, or take a filter off.
							</Typography>
						)}
					</Box>
				) : columns ? (
					<Box>
						<Box
							component='table'
							sx={{
								width: '100%',
								tableLayout: 'fixed',
								borderCollapse: 'collapse',
								'& th, & td': {
									borderBottom: `1px solid ${colors.line}`,
									p: 1.75,
									textAlign: 'left',
									verticalAlign: 'middle',
								},
								'& thead th': {
									bgcolor: colors.surface,
									color: colors.muted,
									fontSize: '0.875rem',
								},
								// On a phone, each row is a block, with nothing to scroll
								'@media (max-width: 759px)': {
									display: 'block',
									'& thead': { display: 'none' },
									'& tbody, & tr': { display: 'block' },
									'& tr': {
										py: 1.5,
										borderBottom: `1px solid ${colors.line}`,
									},
									'& td': {
										display: 'block',
										border: 0,
										px: 0,
										py: 0.5,
									},
								},
							}}
						>
							<thead>
								<tr>
									{columns.map((column) => (
										<Box
											component='th'
											key={column.label}
											scope='col'
											sx={{ width: column.width }}
										>
											{column.label}
										</Box>
									))}
								</tr>
							</thead>
							<tbody>{children}</tbody>
						</Box>
					</Box>
				) : (
					<Box sx={{ borderTop: `1px solid ${colors.line}` }}>
						{children}
					</Box>
				)}
				{results > 0 && (
					<Box
						sx={{
							display: 'flex',
							justifyContent: 'flex-end',
							py: 2,
						}}
					>
						<Pagination
							color='primary'
							count={Math.ceil(results / pageSize)}
							onChange={(_, value) => setPage(value)}
							page={page}
							shape='rounded'
						/>
					</Box>
				)}
			</PageContainer>
		</>
	);
}

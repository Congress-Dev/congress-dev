import SearchIcon from '@mui/icons-material/Search';
import {
	Alert,
	Box,
	Button,
	CircularProgress,
	InputAdornment,
	Link as MuiLink,
	Paper,
	TextField,
	Typography,
} from '@mui/material';
import type { Params } from 'next/dist/server/request/params';
import Form from 'next/form';
import Link from 'next/link';
import { Suspense } from 'react';
import type { RouterOutputs } from '~/trpc/react';
import { api } from '~/trpc/server';
import {
	getOutline,
	groupByShown,
	MAX_TEXT_QUERY,
	type Outline,
	withParents,
} from '~/utils/billText';
import { Clause, type ClauseRow, type CodeMatch } from './clause';

type SearchResult = RouterOutputs['bill']['searchText'];

const count = (number: number, name: string) =>
	`${number.toLocaleString('en-US')} ${name}${number === 1 ? '' : 's'}`;

function Clauses({ rows, outline }: { rows: ClauseRow[]; outline: Outline }) {
	return rows.map((row) => (
		<Clause
			clause={row}
			depth={outline.depth.get(row.legislation_content_id) ?? 0}
			key={row.legislation_content_id}
		/>
	));
}

function Related({ rows, ids }: { rows: ClauseRow[]; ids: number[] }) {
	const byId = new Map(rows.map((row) => [row.legislation_content_id, row]));
	return (
		<Paper sx={{ p: 2, mb: 2 }} variant='outlined'>
			<Typography component='h2' variant='subtitle2'>
				Sections that may be related
			</Typography>
			<Typography color='text.secondary' variant='body2'>
				These don't have the words, but a model finds them close in
				meaning. It can be wrong.
			</Typography>
			<Box component='ul' sx={{ m: 0, mt: 1, pl: 3 }}>
				{ids.map((id) => (
					<li key={id}>
						<MuiLink href={`#clause-${id}`} variant='body2'>
							{byId.get(id)?.section_display}{' '}
							{byId.get(id)?.heading}
						</MuiLink>
					</li>
				))}
			</Box>
		</Paper>
	);
}

function SearchResults({
	rows,
	outline,
	result,
}: {
	rows: ClauseRow[];
	outline: Outline;
	result: SearchResult;
}) {
	const matches = new Map(
		result.clauses.map((x) => [x.legislation_content_id, x]),
	);
	const code = new Map<number, CodeMatch[]>();
	for (const x of result.code) {
		const list = code.get(x.legislation_content_id) ?? [];
		list.push(x);
		code.set(x.legislation_content_id, list);
	}
	const found = new Set([...matches.keys(), ...code.keys()]);
	const sections = new Set([...found].map((id) => outline.section.get(id)));
	const shown = withParents(rows, [...found, ...result.related]);

	return (
		<>
			<Typography role='status' sx={{ mb: 1 }} variant='body2'>
				{found.size > 0
					? `Found in ${count(found.size, 'clause')} of ${count(sections.size, 'section')}.`
					: 'No clause has these words, or changes a part of the US Code that does.'}
				{result.synonyms.length > 0 && (
					<Box component='span' sx={{ color: 'text.secondary' }}>
						{' '}
						Also looked for: {result.synonyms.join(', ')}.
					</Box>
				)}
			</Typography>
			{result.related.length > 0 && (
				<Related ids={result.related} rows={rows} />
			)}
			{shown.size > 0 &&
				groupByShown(rows, shown, outline.section, result.related).map(
					(group) =>
						group.shown ? (
							group.rows.map((row) => {
								const id = row.legislation_content_id;
								return (
									<Clause
										clause={row}
										code={code.get(id)}
										depth={outline.depth.get(id) ?? 0}
										key={id}
										match={matches.get(id)}
									/>
								);
							})
						) : (
							<Box
								component='details'
								key={group.rows[0]?.legislation_content_id}
								// Without matches, these are the result
								open={
									group.related !== undefined &&
									found.size === 0
								}
								sx={{ my: 0.5 }}
							>
								<Typography
									color='text.secondary'
									component='summary'
									sx={{ cursor: 'pointer' }}
									variant='caption'
								>
									{group.related
										? `The text of this section (${count(group.rows.length, 'clause')})`
										: count(
												group.rows.length,
												'other clause',
											)}
								</Typography>
								<Clauses outline={outline} rows={group.rows} />
							</Box>
						),
				)}
		</>
	);
}

async function BillText({ billId, query }: { billId: number; query: string }) {
	const text = await api.bill.text({ id: billId });
	if (!text) {
		return <Typography>This bill has no text yet.</Typography>;
	}

	const rows = text.legislation_content;
	const outline = getOutline(rows);
	const result = query
		? await api.bill
				.searchText({ versionId: text.legislation_version_id, query })
				.catch(() => null)
		: null;

	if (result) {
		return <SearchResults outline={outline} result={result} rows={rows} />;
	}
	return (
		<>
			{query && (
				<Alert severity='error' sx={{ mb: 2 }}>
					The search is not available right now. This is the whole
					text.
				</Alert>
			)}
			<Clauses outline={outline} rows={rows} />
		</>
	);
}

export default async function BillTextPage({
	params,
	searchParams,
}: {
	params: Promise<Params>;
	searchParams: Promise<{ q?: string | string[] }>;
}) {
	const billId = (await params).billId as string;
	const { q } = await searchParams;
	const query = (Array.isArray(q) ? q[0] : q)
		?.trim()
		.slice(0, MAX_TEXT_QUERY);
	const path = `/congress/bills/${billId}/text`;

	return (
		<>
			<Form action={path} role='search' scroll={false}>
				<Box sx={{ display: 'flex', gap: 1, my: 2 }}>
					<TextField
						defaultValue={query}
						fullWidth
						key={query}
						name='q'
						placeholder='Search this bill and the laws it changes'
						size='small'
						slotProps={{
							htmlInput: {
								'aria-label':
									'Search this bill and the laws it changes',
								maxLength: MAX_TEXT_QUERY,
							},
							input: {
								startAdornment: (
									<InputAdornment position='start'>
										<SearchIcon />
									</InputAdornment>
								),
							},
						}}
					/>
					<Button type='submit' variant='outlined'>
						Search
					</Button>
					{query && (
						<Button component={Link} href={path} scroll={false}>
							Clear
						</Button>
					)}
				</Box>
			</Form>
			<Suspense fallback={<CircularProgress />} key={query}>
				<BillText billId={Number(billId)} query={query ?? ''} />
			</Suspense>
		</>
	);
}

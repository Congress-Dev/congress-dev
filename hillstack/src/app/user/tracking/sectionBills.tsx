import CloseIcon from '@mui/icons-material/Close';
import {
	Box,
	Chip,
	IconButton,
	List,
	ListItem,
	ListItemButton,
	ListItemText,
	Link as MuiLink,
	Paper,
	Tooltip,
	Typography,
} from '@mui/material';
import Link from 'next/link';
import { useState } from 'react';
import { ordinal } from '~/constants';
import { colors } from '~/theme/tokens';
import { api, type RouterOutputs } from '~/trpc/react';
import { BILL_STAGES, LAW_STAGE } from '~/utils/billStatus';
import { formatCitation, isAtOrBelow } from '~/utils/uscCitation';
import {
	describeRecord,
	formatDay,
	getRecordPath,
	getStatusText,
	hasEnded,
	type TrackedBill,
} from './utils';

const MAX_LINES = 4;

const FILTERS: {
	label: string;
	test: (bill: TrackedBill) => boolean;
}[] = [
	{ label: 'All', test: () => true },
	{
		label: 'Not passed yet',
		test: (bill) => bill.stage < 2 && !hasEnded(bill),
	},
	{
		label: 'Passed a chamber',
		test: (bill) => bill.stage === 2 || bill.stage === 3,
	},
	{ label: 'Law', test: (bill) => bill.stage === LAW_STAGE },
	{
		label: 'Debated on the floor',
		test: (bill) => bill.record.some((x) => x.debated),
	},
];

function Progress({ bill }: { bill: TrackedBill }) {
	const done =
		bill.stage === LAW_STAGE
			? colors.law
			: hasEnded(bill)
				? colors.lineStrong
				: colors.blue;
	return (
		<Box
			aria-label={`Stage ${bill.stage + 1} of ${BILL_STAGES.length}: ${BILL_STAGES[bill.stage]}`}
			role='img'
			sx={{
				display: 'grid',
				gridTemplateColumns: `repeat(${BILL_STAGES.length}, 1fr)`,
				gap: 0.5,
			}}
		>
			{BILL_STAGES.map((stage, index) => (
				<Box
					key={stage}
					sx={{
						height: 6,
						bgcolor: index <= bill.stage ? done : colors.barOff,
					}}
				/>
			))}
		</Box>
	);
}

function More({ count, href }: { count: number; href: string }) {
	if (count <= 0) return null;
	return (
		<MuiLink component={Link} href={href} underline='hover'>
			{count} more
		</MuiLink>
	);
}

function BillCard({
	bill,
	changes,
	isNew,
}: {
	bill: TrackedBill;
	changes: TrackedBill['changes'];
	isNew: boolean;
}) {
	const path = `/congress/bills/${bill.id}`;
	return (
		<Paper
			component='article'
			sx={{ p: 2, display: 'flex', flexDirection: 'column', gap: 1.5 }}
		>
			<Box
				sx={{
					display: 'flex',
					flexWrap: 'wrap',
					justifyContent: 'space-between',
					columnGap: 2,
				}}
			>
				<Typography
					component='h2'
					sx={{ lineHeight: 1.3 }}
					variant='h4'
				>
					<MuiLink
						component={Link}
						href={`${path}/overview`}
						underline='hover'
					>
						{bill.title}
					</MuiLink>
				</Typography>
				<Typography color='textSecondary'>
					{bill.number}
					{bill.congress && `, ${ordinal(bill.congress)}`}
				</Typography>
			</Box>
			<Progress bill={bill} />
			<Box
				sx={{
					display: 'flex',
					flexWrap: 'wrap',
					alignItems: 'center',
					columnGap: 1.5,
				}}
			>
				<Typography
					color={bill.stage === LAW_STAGE ? 'success' : undefined}
					sx={{ fontWeight: 'bold' }}
				>
					{getStatusText(bill)}
				</Typography>
				<Typography color='textSecondary'>
					{formatDay(bill.status.date)}
				</Typography>
				{isNew && <Chip color='primary' label='New' size='small' />}
				<Typography sx={{ ml: 'auto' }} variant='caption'>
					{BILL_STAGES[bill.stage]}
				</Typography>
			</Box>
			<Box
				sx={{
					display: 'grid',
					gridTemplateColumns: { xs: '1fr', sm: '2fr 3fr' },
					gap: 2,
					pt: 1.5,
					borderTop: 1,
					borderColor: 'divider',
				}}
			>
				<Box sx={{ display: 'flex', flexDirection: 'column' }}>
					<Typography component='h3' variant='caption'>
						What it changes
					</Typography>
					{changes.slice(0, MAX_LINES).map(({ ident, kind }) => (
						<MuiLink
							component={Link}
							href={`${path}/changes`}
							key={`${ident} ${kind}`}
							underline='hover'
						>
							{`${formatCitation(ident)} ${kind}`}
						</MuiLink>
					))}
					<More
						count={changes.length - MAX_LINES}
						href={`${path}/changes`}
					/>
				</Box>
				<Box sx={{ display: 'flex', flexDirection: 'column' }}>
					<Typography component='h3' variant='caption'>
						Congressional Record
					</Typography>
					{bill.record.length === 0 && (
						<Typography color='textSecondary'>
							Not mentioned yet
						</Typography>
					)}
					{bill.record.slice(0, MAX_LINES).map((entry) => (
						<Box key={entry.granuleId}>
							<MuiLink
								component={Link}
								href={getRecordPath(entry)}
								title={entry.title ?? undefined}
								underline='hover'
							>
								{`${describeRecord(entry)}, ${formatDay(entry.date)}`}
							</MuiLink>{' '}
							<Typography color='textSecondary' component='span'>
								{entry.pages}
							</Typography>
						</Box>
					))}
					<More
						count={bill.record.length - MAX_LINES}
						href={`${path}/debates`}
					/>
				</Box>
			</Box>
		</Paper>
	);
}

export function SectionBills({
	data,
	isNew,
}: {
	data: RouterOutputs['tracking']['sections'];
	isNew: (day: string | null) => boolean;
}) {
	const { sections, bills, total } = data;
	const [picked, setPicked] = useState<string | null>(null);
	const [filter, setFilter] = useState(0);
	const utils = api.useUtils();
	const remove = api.tracking.removeSection.useMutation({
		onSuccess: () => {
			utils.tracking.sections.invalidate();
			utils.user.invalidate();
		},
	});

	// It may have been removed
	const section = sections.find((x) => x.ident === picked)?.ident;
	const shown = bills.filter(
		(bill) =>
			(!section || bill.sections.includes(section)) &&
			FILTERS[filter]?.test(bill),
	);

	const items = [
		{
			ident: undefined,
			title: 'All sections',
			heading: 'Every bill that changes one of them',
			count: bills.length,
		},
		...sections.map(({ ident, heading }) => ({
			ident,
			title: formatCitation(ident),
			heading,
			count: bills.filter((bill) => bill.sections.includes(ident)).length,
		})),
	];

	return (
		<Box
			sx={{
				display: 'grid',
				gridTemplateColumns: { xs: '1fr', md: '320px minmax(0, 1fr)' },
				gap: 3,
				alignItems: 'start',
			}}
		>
			<Paper
				sx={{ maxHeight: { xs: 300, md: 'none' }, overflow: 'auto' }}
			>
				<List aria-label='Tracked sections' disablePadding>
					{items.map(({ ident, title, heading, count }) => (
						<ListItem
							disablePadding
							divider
							key={ident ?? 'all'}
							secondaryAction={
								ident && (
									<Tooltip title='Stop tracking'>
										<IconButton
											aria-label={`Stop tracking ${title}`}
											disabled={remove.isPending}
											edge='end'
											onClick={() =>
												remove.mutate({ ident })
											}
											size='small'
										>
											<CloseIcon fontSize='small' />
										</IconButton>
									</Tooltip>
								)
							}
						>
							<ListItemButton
								aria-pressed={ident === section}
								onClick={() => setPicked(ident ?? null)}
								selected={ident === section}
							>
								<ListItemText
									primary={title}
									secondary={heading}
									slotProps={{
										primary: { sx: { fontWeight: 'bold' } },
									}}
								/>
								<Typography sx={{ ml: 1 }} variant='h3'>
									{count}
								</Typography>
							</ListItemButton>
						</ListItem>
					))}
				</List>
			</Paper>

			<Box
				sx={{
					display: 'flex',
					flexDirection: 'column',
					gap: 2,
					minWidth: 0,
				}}
			>
				<Box
					aria-label='Filter by status'
					role='group'
					sx={{ display: 'flex', flexWrap: 'wrap', gap: 1 }}
				>
					{FILTERS.map(({ label }, index) => (
						<Chip
							aria-pressed={index === filter}
							color={index === filter ? 'primary' : 'default'}
							key={label}
							label={label}
							onClick={() => setFilter(index)}
							variant={index === filter ? 'filled' : 'outlined'}
						/>
					))}
				</Box>
				{shown.map((bill) => (
					<BillCard
						bill={bill}
						changes={bill.changes.filter(
							(x) => !section || isAtOrBelow(x.ident, section),
						)}
						isNew={isNew(bill.latestDate)}
						key={bill.id}
					/>
				))}
				{shown.length === 0 && (
					<Typography
						color='textSecondary'
						sx={{ py: 6, textAlign: 'center' }}
					>
						No bills match.
					</Typography>
				)}
				{total > bills.length && (
					<Typography variant='caption'>
						{`Only the ${bills.length} bills with the latest activity are shown and counted, out of ${total}.`}
					</Typography>
				)}
			</Box>
		</Box>
	);
}

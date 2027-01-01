import {
	Box,
	Button,
	Chip,
	type ChipProps,
	Link as MuiLink,
	Typography,
} from '@mui/material';
import Link from 'next/link';
import { useMemo, useState } from 'react';
import { formatCitation } from '~/utils/uscCitation';
import {
	type ActivityBill,
	type ActivityEvent,
	type EventType,
	formatDay,
	getEvents,
} from './utils';

const PAGE_SIZE = 50;

const COLORS: Record<EventType, ChipProps['color']> = {
	Status: 'success',
	Vote: 'primary',
	Record: 'warning',
	'New bill': 'default',
};

const TYPES = Object.keys(COLORS) as EventType[];

function Event({ event }: { event: ActivityEvent }) {
	const { type, text, bill, link } = event;
	return (
		<Box sx={{ display: 'flex', gap: 2, alignItems: 'flex-start' }}>
			<Chip
				color={COLORS[type]}
				label={type}
				size='small'
				sx={{ width: 80, flexShrink: 0 }}
			/>
			<Box sx={{ minWidth: 0 }}>
				<Typography sx={{ fontWeight: 'bold' }}>{text}</Typography>
				<Typography color='textSecondary'>
					<MuiLink
						component={Link}
						href={`/congress/bills/${bill.id}/overview`}
						underline='hover'
					>
						{`${bill.number} ${bill.title}`}
					</MuiLink>
					{bill.sections.length
						? ` changes ${bill.sections.map(formatCitation).join(', ')}`
						: ', which you follow'}
				</Typography>
				<MuiLink component={Link} href={link.href} underline='hover'>
					{link.label}
				</MuiLink>
			</Box>
		</Box>
	);
}

export function ActivityFeed({ bills }: { bills: ActivityBill[] }) {
	const [type, setType] = useState<EventType | null>(null);
	const [limit, setLimit] = useState(PAGE_SIZE);
	const events = useMemo(() => getEvents(bills), [bills]);

	const matching = events.filter((x) => !type || x.type === type);
	const days = new Map<string, ActivityEvent[]>();
	for (const event of matching.slice(0, limit)) {
		days.set(event.date, [...(days.get(event.date) ?? []), event]);
	}

	return (
		<Box sx={{ maxWidth: 960 }}>
			<Box
				aria-label='Filter by type'
				role='group'
				sx={{ display: 'flex', flexWrap: 'wrap', gap: 1, mb: 2 }}
			>
				{[null, ...TYPES].map((x) => (
					<Chip
						aria-pressed={x === type}
						color={x === type ? 'primary' : 'default'}
						key={x ?? 'All'}
						label={x ?? 'All'}
						onClick={() => {
							setType(x);
							setLimit(PAGE_SIZE);
						}}
						variant={x === type ? 'filled' : 'outlined'}
					/>
				))}
			</Box>
			{[...days].map(([day, items]) => (
				<Box
					component='section'
					key={day}
					sx={{
						display: 'grid',
						gridTemplateColumns: { xs: '1fr', sm: '110px 1fr' },
						gap: 2,
						py: 2,
						borderTop: 1,
						borderColor: 'divider',
					}}
				>
					<Typography component='h2' sx={{ pt: 0.5 }} variant='h5'>
						{formatDay(day)}
					</Typography>
					<Box
						sx={{
							display: 'flex',
							flexDirection: 'column',
							gap: 2,
						}}
					>
						{items.map((event) => (
							<Event event={event} key={event.key} />
						))}
					</Box>
				</Box>
			))}
			{matching.length === 0 && (
				<Typography
					color='textSecondary'
					sx={{ py: 6, textAlign: 'center' }}
				>
					Nothing has happened yet.
				</Typography>
			)}
			{matching.length > limit && (
				<Button onClick={() => setLimit(limit + PAGE_SIZE)}>
					Show earlier
				</Button>
			)}
		</Box>
	);
}

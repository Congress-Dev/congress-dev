'use client';

import ExpandMoreIcon from '@mui/icons-material/ExpandMore';
import { Box, Button, Chip, Skeleton, Typography } from '@mui/material';
import type { inferRouterOutputs } from '@trpc/server';
import type { amendmentstatus } from 'generated/prisma/enums';
import Link from 'next/link';
import { useState } from 'react';
import { AmendmentStatusLabel } from '~/enums';
import type { AppRouter } from '~/server/api/root';
import { api } from '~/trpc/react';

type Amendment = inferRouterOutputs<AppRouter>['amendment']['list'][number];

const statusColors: Partial<Record<amendmentstatus, 'success' | 'error'>> = {
	agreed: 'success',
	rejected: 'error',
};

function amendmentName({
	chamber,
	number,
}: Pick<Amendment, 'chamber' | 'number'>) {
	return `${chamber === 'House' ? 'H.Amdt.' : 'SA'} ${number}`;
}

function AmendmentText({ id }: { id: number }) {
	const { data, isError } = api.amendment.text.useQuery({ id });

	if (isError) {
		return (
			<Typography color='text.secondary' variant='body2'>
				The text could not be loaded. Try again later.
			</Typography>
		);
	}

	if (!data) {
		return <Skeleton height={80} />;
	}

	return (
		<Box sx={{ bgcolor: 'action.hover', borderRadius: 1, p: 1.5 }}>
			<Box
				component='pre'
				sx={{
					fontFamily: 'monospace',
					fontSize: 12,
					lineHeight: 1.6,
					m: 0,
					maxHeight: 480,
					overflow: 'auto',
					whiteSpace: 'pre-wrap',
				}}
				tabIndex={0}
			>
				{data.text}
				{data.truncated && '…'}
			</Box>
			{data.recordHref && (
				<Typography
					color='primary'
					component={Link}
					href={data.recordHref}
					sx={{ display: 'inline-block', mt: 1 }}
					variant='caption'
				>
					{data.truncated
						? 'Only the beginning is shown. Read all of it in the Congressional Record'
						: 'View in the Congressional Record'}
				</Typography>
			)}
		</Box>
	);
}

export function AmendmentRow({ amendment }: { amendment: Amendment }) {
	const [open, setOpen] = useState(false);
	const { sponsor, vote } = amendment;
	const date = amendment.latest_action_date ?? amendment.submitted_date;
	const summary = amendment.purpose ?? amendment.description;
	const from = [sponsor?.party?.[0], sponsor?.state].filter(Boolean);

	const details = [
		amendment.cosponsorCount > 0 &&
			`${amendment.cosponsorCount} cosponsor${amendment.cosponsorCount === 1 ? '' : 's'}`,
		amendment.parent_amendment &&
			`Amends ${amendmentName(amendment.parent_amendment)}`,
		amendment.childCount > 0 &&
			`${amendment.childCount} amendment${amendment.childCount === 1 ? '' : 's'} to this`,
	].filter(Boolean);

	return (
		<Box sx={{ borderBottom: 1, borderColor: 'divider', py: 1.5 }}>
			<Box
				sx={{
					alignItems: 'center',
					columnGap: 1.5,
					display: 'flex',
					flexWrap: 'wrap',
					rowGap: 0.5,
				}}
			>
				<Typography fontWeight='bold'>
					{amendmentName(amendment)}
				</Typography>
				<Chip
					color={statusColors[amendment.status] ?? 'default'}
					label={AmendmentStatusLabel[amendment.status]}
					size='small'
					variant='outlined'
				/>
				{vote && (
					<Typography variant='body2'>
						{`${vote.yeas} – ${vote.nays}`}
					</Typography>
				)}
				{date && (
					<Typography sx={{ ml: 'auto' }} variant='caption'>
						{date.toLocaleDateString('en-US', {
							day: 'numeric',
							month: 'short',
							timeZone: 'UTC',
							year: 'numeric',
						})}
					</Typography>
				)}
			</Box>
			{summary && (
				<Typography sx={{ mt: 0.5 }} variant='body2'>
					{summary}
				</Typography>
			)}
			<Box
				sx={{
					alignItems: 'center',
					columnGap: 2,
					display: 'flex',
					flexWrap: 'wrap',
					mt: 0.5,
				}}
			>
				{sponsor && (
					<Typography
						color='primary'
						component={Link}
						href={`/congress/legislators/${sponsor.bioguide_id}`}
						variant='body2'
					>
						{`${sponsor.first_name} ${sponsor.last_name}`}
						{from.length > 0 && ` (${from.join('-')})`}
					</Typography>
				)}
				{details.map((detail) => (
					<Typography key={String(detail)} variant='caption'>
						{detail}
					</Typography>
				))}
				{amendment.hasText && (
					<Button
						aria-expanded={open}
						endIcon={
							<ExpandMoreIcon
								sx={{
									transform: open ? 'rotate(180deg)' : 'none',
								}}
							/>
						}
						onClick={() => setOpen(!open)}
						size='small'
						sx={{ ml: 'auto', textTransform: 'none' }}
					>
						Text
					</Button>
				)}
			</Box>
			{open && <AmendmentText id={amendment.legislation_amendment_id} />}
		</Box>
	);
}

'use client';

import ChevronRightIcon from '@mui/icons-material/ChevronRight';
import ExpandMoreIcon from '@mui/icons-material/ExpandMore';
import { Box, IconButton, Skeleton, Typography } from '@mui/material';
import Link from 'next/link';
import { useParams } from 'next/navigation';
import { type ReactNode, useEffect, useRef, useState } from 'react';
import { colors } from '~/theme/tokens';
import { api } from '~/trpc/react';
import {
	formatUSCodeHeading,
	getTitleIdent,
	getTitleOfIdent,
	getUSCodePath,
	parseUSCodePath,
	titleCase,
	type USCodeLocation,
} from '~/utils/uscode';

interface TreeState {
	location: USCodeLocation;
	/** Ids of the chapters and such that contain the open section */
	parentIds: number[];
}

function TreeRow({
	children,
	href,
	isCurrent,
	isParent = false,
	label,
}: {
	/** What is inside. It's only rendered, and so only loaded, when this is open. */
	children?: ReactNode;
	href: string;
	isCurrent: boolean;
	/** Whether the open section is in this */
	isParent?: boolean;
	label: string;
}) {
	const row = useRef<HTMLDivElement>(null);
	const [open, setOpen] = useState(isParent || isCurrent);
	useEffect(() => {
		if (isParent || isCurrent) setOpen(true);
	}, [isParent, isCurrent]);
	useEffect(() => {
		// Not scrollIntoView, that also scrolls the page itself
		const tree = row.current?.closest('nav')?.parentElement;
		if (!isCurrent || !row.current || !tree) return;
		const offset =
			row.current.getBoundingClientRect().top -
			tree.getBoundingClientRect().top;
		if (offset < 0 || offset > tree.clientHeight - 40) {
			tree.scrollTop += offset - tree.clientHeight / 2;
		}
	}, [isCurrent]);

	return (
		<Box component='li' sx={{ listStyle: 'none' }}>
			<Box
				ref={row}
				sx={{
					display: 'flex',
					alignItems: 'flex-start',
					borderLeft: `4px solid ${isCurrent ? colors.gold : 'transparent'}`,
					bgcolor: isCurrent ? colors.band : undefined,
					fontWeight: isCurrent ? 700 : undefined,
					'&:hover': { bgcolor: colors.band },
				}}
			>
				{children ? (
					<IconButton
						aria-expanded={open}
						aria-label={`${open ? 'Collapse' : 'Expand'} ${label}`}
						onClick={() => setOpen(!open)}
						size='small'
						sx={{ p: 0.25 }}
					>
						{open ? (
							<ExpandMoreIcon fontSize='small' />
						) : (
							<ChevronRightIcon fontSize='small' />
						)}
					</IconButton>
				) : (
					<Box sx={{ width: 24, flexShrink: 0 }} />
				)}
				<Typography
					aria-current={isCurrent ? 'page' : undefined}
					component={Link}
					href={href}
					prefetch={false}
					sx={{
						flex: 1,
						py: 0.25,
						color: 'inherit',
						fontWeight: 'inherit',
						textDecoration: 'none',
					}}
					variant='body2'
				>
					{label}
				</Typography>
			</Box>
			{children && open && (
				<Box component='ul' sx={{ m: 0, pl: 1.5 }}>
					{children}
				</Box>
			)}
		</Box>
	);
}

function TreeBranch({
	chapterId,
	parentId,
	state,
}: {
	chapterId: number;
	parentId: number | null;
	state: TreeState;
}) {
	const { data } = api.uscode.children.useQuery({ chapterId, parentId });
	const { release, ident, occurrence } = state.location;
	if (!data) return <Skeleton component='li' sx={{ mx: 3 }} />;

	return data.map((item) => (
		<TreeRow
			href={getUSCodePath(release, item.usc_ident, item.occurrence ?? 1)}
			isCurrent={
				item.usc_ident === ident &&
				(item.occurrence ?? 1) === occurrence
			}
			isParent={state.parentIds.includes(item.usc_section_id)}
			key={item.usc_section_id}
			label={formatUSCodeHeading(item)}
		>
			{item.content_type !== 'section' && (
				<TreeBranch
					chapterId={chapterId}
					parentId={item.usc_section_id}
					state={state}
				/>
			)}
		</TreeRow>
	));
}

/** All titles of the open release, expanded up to what is open */
export function USCodeTree() {
	const { path } = useParams<{ path?: string[] }>();
	const location = parseUSCodePath(path);
	const { release, ident, occurrence } = location;
	const titleIdent = ident && getTitleOfIdent(ident);
	const { data: titles } = api.uscode.titles.useQuery({ release });
	const { data: parents } = api.uscode.parents.useQuery(
		{ release, ident: ident ?? '', occurrence },
		{ enabled: !!ident && ident !== titleIdent },
	);
	const state = {
		location,
		parentIds: parents?.map((parent) => parent.usc_section_id) ?? [],
	};

	return (
		<Box aria-label='Titles' component='nav'>
			<Box component='ul' sx={{ m: 0, p: 0 }}>
				{titles?.map((title) => {
					const itemIdent = getTitleIdent(title.short_title ?? '');
					return (
						<TreeRow
							href={getUSCodePath(release, itemIdent)}
							isCurrent={itemIdent === ident}
							isParent={itemIdent === titleIdent}
							key={title.usc_chapter_id}
							label={`${title.short_title} - ${titleCase(title.long_title ?? '')}`}
						>
							<TreeBranch
								chapterId={title.usc_chapter_id}
								parentId={null}
								state={state}
							/>
						</TreeRow>
					);
				})}
			</Box>
		</Box>
	);
}

import {
	Box,
	Card,
	CircularProgress,
	List,
	ListItemButton,
	ListItemText,
	ListSubheader,
	Typography,
} from '@mui/material';
import type { Params } from 'next/dist/server/request/params';
import Link from 'next/link';
import { Suspense } from 'react';
import { LegalText } from '~/components/ui';
import type { DiffTreeNode as TreeNode } from '~/server/api/helpers/bill';
import { colors } from '~/theme/tokens';
import { api } from '~/trpc/server';
import {
	formatUSCodeHeading,
	formatUSCodeText,
	titleCase,
} from '~/utils/uscode';
import { TitleOverview } from './overview';

interface NodeProps {
	node: TreeNode;
	diffs: Record<number, Diff>;
	depth?: number;
}

interface Diff {
	section_display: string | null;
	heading: string | null;
	content_str: string | null;
}

const INDENT = 18;

const ContentDisplay = (content: Diff) => {
	return (
		<Box>
			<Box sx={{ display: 'flex' }}>
				<Typography
					sx={{ mr: 0.5, fontSize: 'inherit', fontFamily: 'inherit' }}
					variant={'subtitle2'}
				>
					{formatUSCodeText(content.section_display)}
				</Typography>
				<Typography
					sx={{ flex: 1, fontSize: 'inherit', fontFamily: 'inherit' }}
				>
					{content.heading && content.heading?.trim() !== ''
						? formatUSCodeText(content.heading)
						: formatUSCodeText(content.content_str)}
				</Typography>
			</Box>
			{content.heading && content.heading?.trim() !== '' ? (
				<Typography
					sx={{ ml: 3, fontSize: 'inherit', fontFamily: 'inherit' }}
				>
					{formatUSCodeText(content.content_str)}
				</Typography>
			) : null}
		</Box>
	);
};

const DiffTreeNode: React.FC<NodeProps> = ({ node, diffs, depth = 0 }) => {
	const collapsed = false;

	const hasChildren = node.children && node.children.length > 0;
	const hasChange = !!diffs[node.usc_content_id];
	const theDiff = diffs[node.usc_content_id];
	const newContent =
		!node.section_display && !node.heading && !node.content_str;
	const hasDiff =
		theDiff?.section_display || theDiff?.heading || theDiff?.content_str;

	return (
		<div style={{ marginTop: 2 }}>
			{!newContent && (
				<div
					style={{
						padding: '4px 6px',
						paddingLeft: depth * INDENT,
						background: hasChange ? colors.removed : 'transparent',
						borderLeft: hasChange
							? `3px solid ${colors.removedText}`
							: '3px solid transparent',
						cursor: hasChildren ? 'pointer' : 'default',
						fontFamily: 'inherit',
						display: 'flex',
						alignItems: 'center',
					}}
				>
					{hasChange && (
						<strong style={{ marginRight: 8, flexShrink: 0 }}>
							Was
						</strong>
					)}
					{hasChildren ? (
						<span style={{ marginRight: 4, userSelect: 'none' }}>
							<ContentDisplay {...node} />
						</span>
					) : (
						<ContentDisplay {...node} />
					)}
				</div>
			)}
			{hasDiff && (
				<div
					style={{
						padding: '4px 6px',
						paddingLeft: depth * INDENT,
						background: hasDiff ? colors.added : 'transparent',
						borderLeft: hasDiff
							? `3px solid ${colors.addedText}`
							: '3px solid transparent',
						fontFamily: 'inherit',
						display: 'flex',
						alignItems: 'center',
						marginTop: 2,
					}}
				>
					<span>
						<strong style={{ display: 'block' }}>New text</strong>
						<ContentDisplay
							content_str={theDiff.content_str}
							heading={theDiff.heading ?? node.heading}
							section_display={
								theDiff.section_display ?? node.section_display
							}
						/>
					</span>
				</div>
			)}

			{!collapsed && hasChildren && (
				<div style={{}}>
					{node.children.map((child) => (
						<DiffTreeNode
							depth={depth + 1}
							diffs={diffs}
							key={child.usc_content_id}
							node={child}
						/>
					))}
				</div>
			)}
		</div>
	);
};

async function SectionChanges({
	billId,
	sectionId,
}: {
	billId: number;
	sectionId: number;
}) {
	const { diffs, tree } = await api.bill.diffs({ id: billId, sectionId });

	return tree.map((title) => (
		<Box key={title.usc_content_id} sx={{ py: 1 }}>
			<DiffTreeNode diffs={diffs} node={title} />
		</Box>
	));
}

export default async function BillChangesPage({
	params,
	searchParams,
}: {
	params: Promise<Params>;
	searchParams: Promise<{ section?: string }>;
}) {
	const billId = Number((await params).billId as string);
	const picked = Number((await searchParams).section);

	const sections = await api.bill.diffSections({ id: billId });
	const section =
		sections.find((x) => x.usc_section_id === picked) ?? sections[0];

	if (!section) {
		return (
			<Typography sx={{ p: 2 }}>
				This bill doesn't change the US Code.
			</Typography>
		);
	}

	const titles = new Map<string, typeof sections>();
	for (const x of sections) {
		const title = `${x.usc_chapter.short_title} - ${titleCase(x.usc_chapter.long_title ?? '')}`;
		const list = titles.get(title) ?? [];
		list.push(x);
		titles.set(title, list);
	}

	return (
		<>
			<TitleOverview titles={titles} />
			<Box
				sx={{
					display: 'flex',
					flexDirection: { xs: 'column', md: 'row' },
					alignItems: { md: 'flex-start' },
					gap: 2,
				}}
			>
				<Card
					component='nav'
					sx={{
						width: { md: 320 },
						flexShrink: 0,
						maxHeight: { xs: '35vh', md: '75vh' },
						overflowY: 'auto',
					}}
				>
					{[...titles].map(([title, items]) => (
						<List
							dense
							key={title}
							subheader={
								<ListSubheader sx={{ lineHeight: 1.4, py: 1 }}>
									{`Title ${title}`}
								</ListSubheader>
							}
						>
							{items.map((x) => (
								<ListItemButton
									component={Link}
									href={`?section=${x.usc_section_id}`}
									key={x.usc_section_id}
									scroll={false}
									selected={x === section}
								>
									<ListItemText
										primary={formatUSCodeHeading(
											x.usc_section,
										)}
									/>
								</ListItemButton>
							))}
						</List>
					))}
				</Card>
				<LegalText sx={{ flex: 1, minWidth: 0, p: { xs: 1, md: 2 } }}>
					<Suspense
						fallback={<CircularProgress sx={{ m: 2 }} />}
						key={section.usc_section_id}
					>
						<SectionChanges
							billId={billId}
							sectionId={section.usc_section_id}
						/>
					</Suspense>
				</LegalText>
			</Box>
		</>
	);
}

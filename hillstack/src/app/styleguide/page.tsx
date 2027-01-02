import {
	Alert,
	Box,
	Button,
	Chip,
	Paper,
	Tab,
	Table,
	TableBody,
	TableCell,
	TableHead,
	TableRow,
	Tabs,
	TextField,
	Typography,
} from '@mui/material';
import type { Metadata } from 'next';
import {
	CodeShelf,
	LawTag,
	PageBand,
	PageContainer,
	PartyTag,
	SectionHeading,
	ShelfStrip,
	StageMeter,
	VoteBar,
} from '~/components/ui';
import { colors } from '~/theme/tokens';

export const metadata: Metadata = { title: 'Style guide - Congress.dev' };

function Example({
	name,
	children,
}: {
	name: string;
	children: React.ReactNode;
}) {
	return (
		<Box component='section' sx={{ mb: 5 }}>
			<SectionHeading title={name} />
			<Paper sx={{ p: 3 }}>{children}</Paper>
		</Box>
	);
}

const row = { display: 'flex', flexWrap: 'wrap', gap: 2, alignItems: 'center' };

/** Every shared piece with made-up content. docs/design/hillstack-style.md has the rules. */
export default function StyleGuide() {
	return (
		<>
			<PageBand
				description='The shared pieces of the site, drawn by the same code that the pages use.'
				title='Style guide'
			/>
			<PageContainer sx={{ py: 4 }}>
				<Example name='Colors'>
					<Box sx={row}>
						{Object.entries(colors).map(([name, value]) => (
							<Box key={name} sx={{ width: 120 }}>
								<Box
									sx={{
										height: 48,
										bgcolor: value,
										border: `1px solid ${colors.line}`,
									}}
								/>
								<Typography variant='body2'>{name}</Typography>
								<Typography variant='caption'>
									{value}
								</Typography>
							</Box>
						))}
					</Box>
				</Example>

				<Example name='Type'>
					<Typography component='p' variant='h1'>
						Page title (h1)
					</Typography>
					<Typography component='p' sx={{ mt: 2 }} variant='h2'>
						Section heading (h2)
					</Typography>
					<Typography component='p' sx={{ mt: 1 }} variant='h3'>
						Card title (h3)
					</Typography>
					<Typography component='p' sx={{ mt: 1 }} variant='h4'>
						Row title (h4)
					</Typography>
					<Typography sx={{ mt: 2 }}>
						Body text. A bill may{' '}
						<a href='#top'>link to a section</a> of the US Code.
					</Typography>
					<Typography color='textSecondary' variant='body2'>
						Secondary text, for dates and other details.
					</Typography>
				</Example>

				<Example name='Buttons and fields'>
					<Box sx={row}>
						<Button variant='contained'>Search</Button>
						<Button variant='outlined'>Unfollow</Button>
						<Button color='secondary' variant='contained'>
							Start tracking
						</Button>
						<Button>Text button</Button>
						<TextField
							placeholder='Search bills by title'
							size='small'
						/>
					</Box>
				</Example>

				<Example name='Tags and status'>
					<Box sx={{ ...row, mb: 3 }}>
						<PartyTag party='Republican' />
						<PartyTag party='Democrat' />
						<PartyTag party='Independent' />
						<LawTag label='Became Public Law No: 119-21' />
						<Chip label='Economics and Public Finance' />
					</Box>
					<Box sx={{ ...row, gap: 4 }}>
						<StageMeter stage={0} />
						<StageMeter label='Reported' stage={1} />
						<StageMeter label='Passed Senate' stage={2} />
						<StageMeter label='Passed both' stage={3} />
						<StageMeter label='Became law' stage={4} />
					</Box>
				</Example>

				<Example name='The shelf of US Code titles'>
					<CodeShelf
						height={180}
						lit={
							new Map([
								[15, { count: 10, label: 'Title 15: 10' }],
								[26, { count: 60, label: 'Title 26: 60' }],
								[42, { count: 25, label: 'Title 42: 25' }],
							])
						}
						scale
					/>
					<Typography sx={{ mt: 3, mb: 1 }} variant='body2'>
						The small form, for a table row:
					</Typography>
					<ShelfStrip titles={[15, 26, 42]} />
				</Example>

				<Example name='Vote bar'>
					<VoteBar
						democrat={{ yea: 15, nay: 150 }}
						independent={{ yea: 0, nay: 0 }}
						republican={{ yea: 167, nay: 3 }}
					/>
					<Typography variant='caption'>
						Yes: 167 R, 15 D. No: 3 R, 150 D.
					</Typography>
				</Example>

				<Example name='Tabs'>
					<Tabs value={0}>
						<Tab label='Overview' />
						<Tab label='Text' />
						<Tab label='Changes' />
					</Tabs>
				</Example>

				<Example name='Table'>
					<Table size='small'>
						<TableHead>
							<TableRow>
								<TableCell>Bill</TableCell>
								<TableCell>Status</TableCell>
								<TableCell align='right'>Sections</TableCell>
							</TableRow>
						</TableHead>
						<TableBody>
							<TableRow hover>
								<TableCell>
									<a href='#top'>A sample act</a>
								</TableCell>
								<TableCell>Introduced</TableCell>
								<TableCell align='right'>12</TableCell>
							</TableRow>
						</TableBody>
					</Table>
				</Example>

				<Example name='Messages'>
					<Alert severity='info' sx={{ mb: 1 }}>
						Sign in to follow sections of the US Code.
					</Alert>
					<Alert severity='error'>
						The bill could not be loaded. Try again.
					</Alert>
				</Example>
			</PageContainer>
		</>
	);
}

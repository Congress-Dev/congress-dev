import InfoOutlineIcon from '@mui/icons-material/InfoOutline';
import { Box, Tooltip } from '@mui/material';
import type { Params } from 'next/dist/server/request/params';
import { LegalText } from '~/components/ui';
import { api } from '~/trpc/server';

export default async function BillTextPage({
	params,
}: {
	params: Promise<Params>;
}) {
	const { billId } = await params;

	const data = await api.bill.text({
		id: Number(billId as string),
	});

	const parentMap: { [k: number]: number } = {};

	return (
		<LegalText sx={{ maxWidth: 900, mx: 'auto' }}>
			{data.latestVersion?.legislation_content.map((content) => {
				if (
					!content.parent_id ||
					parentMap[content.parent_id] == null
				) {
					parentMap[content.legislation_content_id] = 0;
				} else if (content.parent_id) {
					parentMap[content.legislation_content_id] =
						(parentMap[content.parent_id] ?? 0) + 1;
				}

				const indent = parentMap[content.legislation_content_id] ?? 0;

				const sectionHeading = indent === 1;

				const sectionSummary = content.legislation_content_summary
					.map((summary) => summary.summary)
					.join(' ');

				return content.heading?.length ||
					content.content_str?.length ? (
					<Box
						key={content.legislation_content_id}
						sx={{
							ml: { xs: indent * 1, md: indent * 3 },
							mb: sectionHeading ? 0.5 : 1,
							mt: sectionHeading ? 3 : 0,
						}}
					>
						<Box
							component={sectionHeading ? 'h2' : 'div'}
							sx={{
								m: 0,
								fontSize: sectionHeading
									? '1.125rem'
									: 'inherit',
								fontWeight: content.heading ? 700 : 400,
							}}
						>
							{content.section_display}{' '}
							{content.heading ?? content.content_str}
							{sectionHeading && sectionSummary.length ? (
								<Tooltip arrow title={sectionSummary}>
									<InfoOutlineIcon
										color='primary'
										sx={{
											fontSize: 18,
											ml: 1,
											verticalAlign: 'middle',
										}}
										tabIndex={0}
										titleAccess='Summary of this section'
									/>
								</Tooltip>
							) : null}
						</Box>
						{content.heading && content.content_str && (
							<Box>{content.content_str}</Box>
						)}
					</Box>
				) : null;
			})}
		</LegalText>
	);
}

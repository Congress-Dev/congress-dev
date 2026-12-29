import { Link as MuiLink } from '@mui/material';
import Link from 'next/link';
import { getUSCodeCitationPath, splitUSCodeText } from '~/utils/uscode';

/** Text of the US Code, with its references to other parts as links */
export function USCodeText({
	text,
	links,
	release,
}: {
	text: string | null;
	links: unknown;
	release: string;
}) {
	return splitUSCodeText(text, links).map((segment, index) =>
		segment.ident ? (
			<MuiLink
				component={Link}
				href={getUSCodeCitationPath(release, segment.ident)}
				key={index}
				prefetch={false}
				underline='hover'
			>
				{segment.text}
			</MuiLink>
		) : (
			segment.text
		),
	);
}

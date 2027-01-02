import { Avatar, Box, Typography } from '@mui/material';
import type { Params } from 'next/dist/server/request/params';
import { LegislatorFollow } from '~/app/congress/legislators/[bioguideId]/follow';
import { LegislatorSpeakingStats } from '~/components/record/LegislatorSpeakingStats';
import {
	BillRows,
	PageBand,
	PageContainer,
	PartyTag,
	SectionHeading,
} from '~/components/ui';
import { stateAbbreviations } from '~/constants';
import { api, HydrateClient } from '~/trpc/server';

interface BiographyData {
	birth?: string;
	education?: string[];
	career?: string[];
	appointment?: string;
	chairman?: string;
	viceChairman?: string;
	elected?: string;
}

interface FormattedBiographyData extends BiographyData {
	age?: number;
	birthDate?: Date;
	birthPlace?: string;
}

function capitalizeFirstLetter(string: string) {
	return string.charAt(0).toUpperCase() + string.slice(1);
}

function parseBiography(text: string | null): FormattedBiographyData {
	const bioData: BiographyData = {};
	const formattedBioData: FormattedBiographyData = {};

	if (!text) {
		return formattedBioData;
	}

	// Split the string into sentences using semicolons and trim whitespace
	const sentences = text
		.split(';')
		.map((sentence) => sentence.trim())
		.filter(Boolean);

	// Extract fields from sentences
	sentences.forEach((sentence) => {
		if (sentence.toLowerCase().includes('born')) {
			bioData.birth = sentence.replace('born in', '');
		} else if (sentence.toLowerCase().includes('graduated')) {
			bioData.education = bioData.education || [];
			bioData.education.push(sentence);
		} else if (sentence.toLowerCase().includes('attended')) {
			bioData.education = bioData.education || [];
			bioData.education.push(sentence);
		} else if (sentence.toLowerCase().includes('staff')) {
			bioData.career = bioData.career || [];
			bioData.career.push(sentence);
		} else if (sentence.toLowerCase().includes('appointed')) {
			bioData.appointment = sentence;
		} else if (sentence.toLowerCase().includes('chairman')) {
			bioData.chairman = sentence;
		} else if (sentence.toLowerCase().includes('vice chairman')) {
			bioData.viceChairman = sentence;
		} else if (sentence.toLowerCase().includes('elected')) {
			bioData.elected = sentence;
		}
	});

	if (bioData.birth) {
		const dateRegex =
			/\b((?:January|February|March|April|May|June|July|August|September|October|November|December)|(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec))\s*(\d{1,2})(?:st|nd|rd|th)?,?\s*(\d{4})\b/;
		const dateMatch = bioData.birth.match(dateRegex);

		let birthPlace = bioData.birth;
		let birthDay = null;
		if (dateMatch != null && dateMatch[0] != null) {
			birthDay = dateMatch[0];
			birthPlace = birthPlace.replace(`, ${birthDay}`, '');
		}

		formattedBioData.birthPlace = birthPlace;

		if (birthDay != null) {
			const birthDate = new Date(birthDay); // Parse the date string
			const today = new Date(); // Get today's date
			let age = today.getFullYear() - birthDate.getFullYear(); // Calculate year difference
			const monthDiff = today.getMonth() - birthDate.getMonth(); // Calculate month difference

			// Adjust age if the current month/day is before the birth month/day
			if (
				monthDiff < 0 ||
				(monthDiff === 0 && today.getDate() < birthDate.getDate())
			) {
				age--;
			}

			formattedBioData.birthDate = birthDate;
			formattedBioData.age = age;
		}
	}

	if (bioData.education) {
		formattedBioData.education = bioData.education.map((item) =>
			capitalizeFirstLetter(item),
		);
	}

	if (bioData.career) {
		formattedBioData.career = bioData.career.map((item) =>
			capitalizeFirstLetter(item),
		);
	}

	if (bioData.elected) {
		formattedBioData.elected = capitalizeFirstLetter(bioData.elected);
	}

	return {
		...bioData,
		...formattedBioData,
	};
}

export default async function LegislatorPage({
	params,
}: {
	params: Promise<Params>;
}) {
	const { bioguideId } = await params;
	const data = await api.legislator.get({
		bioguideId: bioguideId as string,
	});

	const biographyData = parseBiography(data.profile);
	const legislation = data.legislation_sponsorship.map(
		(sponsorship) => sponsorship.legislation,
	);

	const links = [
		data.twitter && {
			href: `https://x.com/${data.twitter}`,
			label: `X: ${data.twitter}`,
		},
		data.facebook && {
			href: `https://facebook.com/${data.facebook}`,
			label: `Facebook: ${data.facebook}`,
		},
		data.youtube && {
			href: `https://youtube.com/@${data.youtube}`,
			label: `YouTube: ${data.youtube}`,
		},
		data.instagram && {
			href: `https://instagram.com/${data.instagram}`,
			label: `Instagram: ${data.instagram}`,
		},
	].filter((link) => !!link);
	const state =
		data.state &&
		stateAbbreviations[data.state as keyof typeof stateAbbreviations];

	return (
		<HydrateClient>
			<PageBand
				actions={
					<LegislatorFollow bioguide_id={bioguideId as string} />
				}
				eyebrow={`U.S. ${data.job}`}
				title={`${data.first_name} ${data.last_name}`}
			>
				<Box
					sx={{
						display: 'flex',
						flexWrap: 'wrap',
						alignItems: 'center',
						gap: 2,
						pb: 3,
					}}
				>
					<Avatar
						alt=''
						src={data.image_url ?? ''}
						sx={{ width: 96, height: 96 }}
					/>
					<PartyTag party={data.party} />
					<Typography component='span'>{state}</Typography>
				</Box>
			</PageBand>
			<PageContainer sx={{ py: 4 }}>
				<Box
					sx={{
						display: 'grid',
						gap: 6,
						gridTemplateColumns: { xs: '1fr', md: '3fr 2fr' },
					}}
				>
					<Box sx={{ minWidth: 0 }}>
						<SectionHeading title='Recent legislation' />
						<BillRows
							bills={legislation.filter((bill) => !!bill)}
						/>
					</Box>
					<Box sx={{ minWidth: 0 }}>
						{biographyData?.elected && (
							<Box sx={{ mb: 4 }}>
								<SectionHeading title='Service' />
								<Typography>{biographyData.elected}</Typography>
							</Box>
						)}
						{links.length > 0 && (
							<Box sx={{ mb: 4 }}>
								<SectionHeading title='Elsewhere' />
								{links.map((link) => (
									<Box key={link.href} sx={{ py: 0.5 }}>
										<a
											href={link.href}
											rel='noreferrer'
											target='_blank'
										>
											{link.label}
										</a>
									</Box>
								))}
							</Box>
						)}
						<LegislatorSpeakingStats
							bioguideId={bioguideId as string}
						/>
					</Box>
				</Box>
			</PageContainer>
		</HydrateClient>
	);
}

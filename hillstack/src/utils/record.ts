const SECTIONS: Record<string, string> = {
	DailyDigest: 'Daily Digest',
	Extensions: 'Extensions of Remarks',
};

export function sectionName(section: string | null): string {
	return section ? (SECTIONS[section] ?? section) : 'Other';
}

export function formatRecordDate(date: Date | string | null): string {
	return date
		? new Date(date).toLocaleDateString('en-US', {
				weekday: 'long',
				year: 'numeric',
				month: 'long',
				day: 'numeric',
				timeZone: 'UTC',
			})
		: 'Unknown date';
}

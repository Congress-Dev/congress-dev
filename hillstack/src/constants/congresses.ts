import type { ToolbarFilterOption } from '~/types/components';

const FIRST_CONGRESS = 117;

/** The Congress sitting on a day; a new one starts on January 3 of odd years */
export function congressOn(day: Date): number {
	const beforeStart = day.getUTCMonth() === 0 && day.getUTCDate() < 3;
	const year = day.getUTCFullYear() - (beforeStart ? 1 : 0);
	return Math.floor((year - 2001) / 2) + 107;
}

export function ordinal(value: number): string {
	const teen = value % 100 >= 11 && value % 100 <= 13;
	const suffix = teen ? 'th' : (['th', 'st', 'nd', 'rd'][value % 10] ?? 'th');
	return `${value}${suffix}`;
}

export const CONGRESS_OPTIONS: ToolbarFilterOption<number>[] = Array.from(
	{ length: congressOn(new Date()) - FIRST_CONGRESS + 1 },
	(_, index) => ({
		value: FIRST_CONGRESS + index,
		label: ordinal(FIRST_CONGRESS + index),
	}),
);

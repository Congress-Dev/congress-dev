import { useEffect, useState } from 'react';
import { toDay } from '~/utils/billStatus';

const KEY = 'tracking-visits';
/** Coming back sooner, such as from a bill, is the same visit */
const SAME_VISIT = 60 * 60 * 1000;

/** The day of the visit before this one, in this browser, as YYYY-MM-DD */
export function useLastVisit(): string | null {
	const [lastVisit, setLastVisit] = useState<string | null>(null);

	useEffect(() => {
		const now = Date.now();
		try {
			const visits = JSON.parse(localStorage.getItem(KEY) ?? '{}');
			let previous: number | null = visits.previous ?? null;
			if (visits.current && now - visits.current > SAME_VISIT) {
				previous = visits.current;
			}
			localStorage.setItem(
				KEY,
				JSON.stringify({ previous, current: now }),
			);
			setLastVisit(previous === null ? null : toDay(new Date(previous)));
		} catch {
			// Without storage, nothing is marked as new
		}
	}, []);

	return lastVisit;
}

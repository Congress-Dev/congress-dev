import { congressOn, ordinal } from '~/constants';
import type { RouterOutputs } from '~/trpc/react';

export type Bill = RouterOutputs['tracking']['followedBills'][number];
export type TrackedBill =
	RouterOutputs['tracking']['sections']['bills'][number];
/** A bill in the activity, with the tracked sections it changes, if any */
export type ActivityBill = Bill & { sections: string[] };
export type RecordEntry = Bill['record'][number];

/** Days come as YYYY-MM-DD, which is midnight in UTC */
export function formatDay(day: string | null): string {
	if (!day) return 'Unknown date';
	const date = new Date(day);
	return date.toLocaleDateString('en-US', {
		month: 'short',
		day: 'numeric',
		timeZone: 'UTC',
		...(date.getUTCFullYear() !== new Date().getFullYear() && {
			year: 'numeric',
		}),
	});
}

/** A bill dies with its Congress, unless it was finished */
export function hasEnded(bill: Bill): boolean {
	return (
		!bill.finished &&
		bill.congress !== null &&
		bill.congress < congressOn(new Date())
	);
}

/** The vote on the passage by a chamber, if it was recorded */
function getPassageVote(bill: Bill, milestone: Bill['status']) {
	return bill.votes.find(
		(vote) =>
			vote.passed &&
			vote.yay !== null &&
			vote.chamber === milestone.chamber &&
			vote.date === milestone.date &&
			/pass|agree/i.test(vote.question ?? '') &&
			!/amendment|recommit/i.test(vote.question ?? ''),
	);
}

export function getStatusText(bill: Bill): string {
	const vote = bill.status.chamber && getPassageVote(bill, bill.status);
	const label = vote
		? `${bill.status.label}, ${vote.yay} to ${vote.nay}`
		: bill.status.label;
	return hasEnded(bill) && bill.congress
		? `Ended with the ${ordinal(bill.congress)} Congress. ${label}`
		: label;
}

export function describeRecord(entry: RecordEntry): string {
	const verb = entry.debated ? 'Debated' : 'Mentioned';
	if (entry.section === 'Extensions')
		return `${verb} in Extensions of Remarks`;
	return entry.section ? `${verb} in the ${entry.section}` : verb;
}

export const getRecordPath = (entry: RecordEntry) =>
	`/congress/record/${entry.issueId}/${entry.granuleId}`;

export type EventType = 'Status' | 'Vote' | 'Record' | 'New bill';

export interface ActivityEvent {
	key: string;
	type: EventType;
	date: string;
	text: string;
	link: { href: string; label: string };
	bill: ActivityBill;
}

/** Everything that happened to the bills, newest first */
export function getEvents(bills: ActivityBill[]): ActivityEvent[] {
	const events: ActivityEvent[] = [];
	for (const bill of bills) {
		const path = `/congress/bills/${bill.id}`;
		const add = (
			id: string,
			type: EventType,
			date: string | null,
			text: string,
			label: string,
			href: string,
		) => {
			if (!date) return;
			const key = `${bill.id}-${id}`;
			events.push({ key, type, date, text, bill, link: { href, label } });
		};
		bill.milestones.forEach((milestone, index) => {
			// The vote says the same
			if (milestone.chamber && getPassageVote(bill, milestone)) return;
			add(
				`status-${index}`,
				milestone.stage === 0 ? 'New bill' : 'Status',
				milestone.date,
				milestone.label,
				'See what it changes',
				`${path}/changes`,
			);
		});
		for (const vote of bill.votes) {
			const passage = bill.milestones.find(
				(x) => x.chamber && getPassageVote(bill, x) === vote,
			);
			const text = passage
				? passage.label
				: `${vote.chamber ?? 'Vote'}: ${vote.question ?? 'Vote'}, ${vote.passed ? 'passed' : 'failed'}`;
			const tally =
				vote.yay === null ? '' : `, ${vote.yay} to ${vote.nay}`;
			add(
				`vote-${vote.id}`,
				'Vote',
				vote.date,
				text + tally,
				'See the votes',
				`${path}/overview`,
			);
		}
		for (const entry of bill.record) {
			add(
				`record-${entry.granuleId}`,
				'Record',
				entry.date,
				describeRecord(entry),
				`Read it${entry.pages ? `, ${entry.pages}` : ''}`,
				getRecordPath(entry),
			);
		}
	}
	return events.sort((a, b) => b.date.localeCompare(a.date));
}

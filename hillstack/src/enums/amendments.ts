import type { amendmentstatus } from 'generated/prisma/enums';

export const AmendmentStatusLabel: Record<amendmentstatus, string> = {
	agreed: 'Agreed to',
	rejected: 'Rejected',
	tabled: 'Tabled',
	withdrawn: 'Withdrawn',
	fell: 'Fell',
	out_of_order: 'Out of order',
	proposed: 'Proposed',
	submitted: 'Submitted',
};

/** Amendments that nothing has been decided about */
export const undecidedStatuses: amendmentstatus[] = ['proposed', 'submitted'];

/** The other ones, in the order they are listed as filters */
export const decidedStatuses = (
	Object.keys(AmendmentStatusLabel) as amendmentstatus[]
).filter((status) => !undecidedStatuses.includes(status));

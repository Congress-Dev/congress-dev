'use client';

import { Button } from '@mui/material';
import { signIn, useSession } from 'next-auth/react';
import { api } from '~/trpc/react';

export function LegislationFollow({
	legislation_id,
}: {
	legislation_id: number;
}) {
	const utils = api.useUtils();
	const { data: session } = useSession();

	const { data: following, isFetching } =
		api.user.legislationFollowing.useQuery(
			{
				legislation_id,
			},
			{
				enabled: Boolean(session),
			},
		);

	const mutation = api.user.legislationFollow.useMutation({
		onSuccess: () => {
			utils.user.legislationFollowing.invalidate();
			utils.user.legislationFeed.invalidate();
			utils.tracking.followedBills.invalidate();
		},
	});

	return (
		<Button
			disabled={isFetching || mutation.isPending}
			loading={isFetching || mutation.isPending}
			onClick={() => {
				if (!session) {
					signIn('google', { redirect: false });
					return;
				}
				mutation.mutate({
					legislation_id,
				});
			}}
			size='large'
			variant={following ? 'outlined' : 'contained'}
		>
			{!session
				? 'Sign in to follow'
				: following
					? 'Unfollow'
					: 'Follow this bill'}
		</Button>
	);
}

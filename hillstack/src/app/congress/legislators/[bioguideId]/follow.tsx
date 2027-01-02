'use client';
import { Button } from '@mui/material';
import { signIn, useSession } from 'next-auth/react';
import { api } from '~/trpc/react';

export function LegislatorFollow({ bioguide_id }: { bioguide_id: string }) {
	const utils = api.useUtils();
	const { data: session } = useSession();

	const { data: following, isFetching } =
		api.user.legislatorFollowing.useQuery(
			{
				bioguide_id,
			},
			{
				enabled: Boolean(session),
			},
		);

	const mutation = api.user.legislatorFollow.useMutation({
		onSuccess: () => {
			utils.user.legislatorFollowing.invalidate();
			utils.user.legislatorFeed.invalidate();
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
					bioguide_id,
				});
			}}
			size='large'
			variant={following ? 'outlined' : 'contained'}
		>
			{!session ? 'Sign in to follow' : following ? 'Unfollow' : 'Follow'}
		</Button>
	);
}

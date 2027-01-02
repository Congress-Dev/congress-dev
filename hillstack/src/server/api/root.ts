import { adminRouter } from '~/server/api/routers/admin';
import { adminAiRouter } from '~/server/api/routers/adminAi';
import { adminUsersRouter } from '~/server/api/routers/adminUsers';
import { amendmentRouter } from '~/server/api/routers/amendment';
import { billRouter } from '~/server/api/routers/bill';
import { congressionalRecordRouter } from '~/server/api/routers/congressionalRecord';
import { homeRouter } from '~/server/api/routers/home';
import { statsRouter } from '~/server/api/routers/stats';
import { trackingRouter } from '~/server/api/routers/tracking';
import { uscodeRouter } from '~/server/api/routers/uscode';
import { userRouter } from '~/server/api/routers/user';
import { createCallerFactory, createTRPCRouter } from '~/server/api/trpc';
import { committeeRouter } from './routers/committee';
import { legislatorRouter } from './routers/legislator';

/**
 * This is the primary router for your server.
 *
 * All routers added in /api/routers should be manually added here.
 */
export const appRouter = createTRPCRouter({
	admin: adminRouter,
	adminAi: adminAiRouter,
	adminUsers: adminUsersRouter,
	amendment: amendmentRouter,
	bill: billRouter,
	congressionalRecord: congressionalRecordRouter,
	home: homeRouter,
	legislator: legislatorRouter,
	committee: committeeRouter,
	stats: statsRouter,
	tracking: trackingRouter,
	uscode: uscodeRouter,
	user: userRouter,
});

// export type definition of API
export type AppRouter = typeof appRouter;

/**
 * Create a server-side caller for the tRPC API.
 * @example
 * const trpc = createCaller(createContext);
 * const res = await trpc.post.all();
 *       ^? Post[]
 */
export const createCaller = createCallerFactory(appRouter);

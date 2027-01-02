import '~/styles/globals.css';

import type { Metadata } from 'next';
import { Merriweather, Public_Sans } from 'next/font/google';
import ResponsiveAppBar from '~/components/appbar';
import { SessionContext } from '~/contexts/session';
import ThemeRegistry from '~/theme/registry';
import { TRPCReactProvider } from '~/trpc/react';

export const metadata: Metadata = {
	title: 'Congress.dev',
	description: 'Your Gateway to Understanding Federal Legislation.',
	icons: [{ rel: 'icon', url: '/favicon-32x32.png' }],
};

const body = Public_Sans({ subsets: ['latin'], variable: '--font-body' });
const heading = Merriweather({
	subsets: ['latin'],
	weight: ['400', '700'],
	variable: '--font-heading',
});

export default function RootLayout({
	children,
}: Readonly<{ children: React.ReactNode }>) {
	return (
		<html lang='en'>
			<body className={`${body.variable} ${heading.variable}`}>
				<ThemeRegistry options={{ key: 'mui' }}>
					<TRPCReactProvider>
						<SessionContext>
							<ResponsiveAppBar />
							<main>
								<section></section>
								<section>{children}</section>
							</main>
						</SessionContext>
					</TRPCReactProvider>
				</ThemeRegistry>
			</body>
		</html>
	);
}

import { createTheme } from '@mui/material/styles';
import type {} from '@mui/x-data-grid/themeAugmentation';
import { colors, fonts } from './tokens';

declare module '@mui/material/styles' {
	interface PaletteBrandColorOptions {
		accentDark: string;
		accent: string;
		accentLight: string;
	}

	interface Palette {
		brand: PaletteBrandColorOptions;
	}

	interface PaletteOptions {
		brand: PaletteBrandColorOptions;
	}
}

const heading = (size: string, lineHeight = 1.2) => ({
	fontFamily: fonts.heading,
	fontWeight: 700,
	fontSize: size,
	lineHeight,
});

export const theme = createTheme({
	shape: { borderRadius: 2 },
	typography: {
		fontFamily: fonts.body,
		fontSize: 14,
		h1: heading('clamp(1.75rem, 4vw, 2.75rem)', 1.15),
		h2: heading('1.5rem'),
		h3: heading('1.25rem', 1.3),
		h4: heading('1.0625rem', 1.35),
		h5: { fontSize: '0.9375rem', fontWeight: 700, lineHeight: 1.4 },
		h6: { fontSize: '0.8125rem', fontWeight: 700, lineHeight: 1.4 },
		body1: { fontSize: '1rem', lineHeight: 1.55 },
		body2: { fontSize: '0.875rem', lineHeight: 1.5 },
		subtitle1: { fontSize: '0.875rem', display: 'inline-block' },
		subtitle2: {
			fontSize: '0.875rem',
			fontWeight: 700,
			color: colors.muted,
			display: 'inline',
		},
		button: { fontSize: '0.875rem', fontWeight: 700 },
		caption: { fontSize: '0.8125rem', color: colors.muted },
		overline: {
			fontSize: '0.8125rem',
			fontWeight: 700,
			color: colors.muted,
			textTransform: 'none',
			letterSpacing: 0,
			lineHeight: 1.4,
		},
	},
	palette: {
		mode: 'light',
		primary: {
			main: colors.blue,
			dark: colors.blueDark,
			light: '#73b3e7',
			contrastText: colors.white,
		},
		secondary: { main: colors.navy, contrastText: colors.white },
		error: { main: colors.failed, contrastText: colors.white },
		warning: { main: colors.goldText, contrastText: colors.white },
		success: { main: colors.passed, contrastText: colors.white },
		info: { main: colors.law, contrastText: colors.white },
		background: { default: colors.white, paper: colors.white },
		text: { primary: colors.ink, secondary: colors.muted },
		divider: colors.line,
		brand: {
			accentDark: colors.navy,
			accent: colors.band,
			accentLight: colors.line,
		},
	},
	components: {
		MuiCssBaseline: {
			styleOverrides: {
				a: { color: colors.blue, textDecoration: 'underline' },
				'a:hover': { color: colors.blueDark },
				':focus-visible': {
					outline: `3px solid ${colors.blue}`,
					outlineOffset: 2,
				},
			},
		},
		// Buttons, tabs and menu items are not underlined, links or not
		MuiButtonBase: {
			styleOverrides: {
				root: {
					textDecoration: 'none',
					'&:hover': { textDecoration: 'none' },
				},
			},
		},
		MuiButton: {
			defaultProps: { disableElevation: true },
			styleOverrides: {
				root: { textTransform: 'none' },
				contained: {
					'&.MuiButton-colorPrimary:hover': { color: colors.white },
				},
			},
		},
		MuiPaper: {
			defaultProps: { elevation: 0 },
			styleOverrides: {
				root: {
					backgroundImage: 'none',
					border: `1px solid ${colors.line}`,
				},
			},
		},
		// Things that float keep a shadow so they read as above the page
		MuiPopover: {
			styleOverrides: {
				paper: { boxShadow: '0 4px 16px rgb(0 0 0 / 0.16)' },
			},
		},
		MuiAppBar: {
			styleOverrides: {
				root: { border: 0, backgroundColor: colors.navy },
			},
		},
		MuiDrawer: { styleOverrides: { paper: { border: 0 } } },
		MuiTabs: {
			styleOverrides: {
				indicator: { height: 3, backgroundColor: colors.gold },
			},
		},
		MuiTab: {
			styleOverrides: {
				root: {
					textTransform: 'none',
					fontWeight: 600,
					minHeight: 48,
					minWidth: 0,
					'&.Mui-selected': { color: colors.ink, fontWeight: 800 },
				},
			},
		},
		MuiChip: {
			styleOverrides: { root: { borderRadius: 2, fontWeight: 700 } },
		},
		MuiToggleButton: {
			styleOverrides: {
				root: { textTransform: 'none', fontWeight: 700 },
			},
		},
		MuiDataGrid: {
			styleOverrides: {
				root: { borderColor: colors.line },
				columnHeader: { backgroundColor: colors.surface },
				columnHeaderTitle: { fontWeight: 700, color: colors.muted },
			},
		},
		MuiTableCell: {
			styleOverrides: {
				root: { borderColor: colors.line },
				head: {
					fontWeight: 700,
					color: colors.muted,
					backgroundColor: colors.surface,
				},
			},
		},
		MuiOutlinedInput: {
			styleOverrides: {
				root: { backgroundColor: colors.white },
				notchedOutline: { borderColor: colors.lineStrong },
			},
		},
		MuiAvatar: {
			styleOverrides: { circular: { width: 30, height: 30 } },
		},
	},
});

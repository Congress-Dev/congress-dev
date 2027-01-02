/**
 * The only place that colors and fonts are written down.
 * docs/design/hillstack-style.md says when to use each one.
 */
export const colors = {
	// Brand
	navy: '#162e51',
	blue: '#005ea2',
	blueDark: '#1a4480',
	gold: '#e5a000',
	goldBright: '#ffbe2e',
	goldText: '#7a5200',
	// Text and surfaces
	ink: '#1b1b1b',
	muted: '#565c65',
	line: '#dfe1e2',
	lineStrong: '#71767a',
	white: '#ffffff',
	surface: '#f7f7f8',
	band: '#eff6fb',
	strip: '#f0f0f0',
	// Meaning
	passed: '#1d6b33',
	failed: '#b50909',
	law: '#54278f',
	added: '#bfe3c0',
	addedText: '#12351a',
	removed: '#f8d7d4',
	removedText: '#6e1a14',
	paperWarm: '#f4efe4',
	found: '#ffe9a8',
	// The shelf of US Code titles
	spine: '#a9b8cc',
	spineBand: '#93a5bd',
	spineLabel: '#8c2f2b',
	spineNumber: '#1b2b45',
	barOff: '#c9c9c9',
} as const;

/** Party colors: `text` on `tint` for tags, `solid` for bars */
export const partyColors = {
	R: { text: '#a32a20', tint: '#fbe0dd', solid: '#cf4a3e' },
	D: { text: '#134a85', tint: '#dcebfb', solid: '#2f7bc8' },
	I: { text: '#4b3f63', tint: '#e8e3f1', solid: '#8a76b0' },
} as const;

export const fonts = {
	body: "var(--font-body), 'Helvetica Neue', Arial, sans-serif",
	heading: "var(--font-heading), Georgia, 'Times New Roman', serif",
} as const;

/** Widest a page's content gets, in px */
export const PAGE_WIDTH = 1200;

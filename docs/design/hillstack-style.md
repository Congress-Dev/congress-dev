# Hillstack style guide

How the new site (`hillstack/`) looks, and how to build a page that matches.
See it live at `/styleguide`, which draws every shared piece with the real code.

## The idea

It should read like a good government website: plain, calm, and easy to trust. A
navy bar, serif headings, square corners, underlined links, white pages. Gold
marks what changed in the law.

It must never pass for an official site. Every page starts with "Independent
project. Not a government website." Don't use seals, flags, eagles or the "An
official website of the United States government" banner.

The signature is **the shelf**: the 54 titles of the US Code as books, with the
changed ones in gold. Use it where "what does this change?" is the question.

Light theme only for now. There is no dark mode.

## Tokens

All colors and fonts are in `src/theme/tokens.ts`. Don't write a hex color
anywhere else. MUI's theme (`src/theme/utils.ts`) is built from them.

| Token | Use |
|---|---|
| `navy` | Header bar, shelf board, secondary buttons |
| `blue` / `blueDark` | Links, primary buttons / their hover |
| `gold` | Changed things: lit books, bars of changes, the current tab |
| `goldBright`, `goldText` | Gold on navy; gold-colored text on white |
| `ink`, `muted` | Text, secondary text |
| `line`, `lineStrong` | Rules and card borders; field borders |
| `surface`, `band`, `strip` | Cards and table heads; the band under the header; the top strip |
| `passed`, `failed`, `law` | Vote results; bills that became law |
| `added`, `removed` (+ `Text`) | Differences in text, always with underline or strikethrough |
| `partyColors` | Party tags and vote bars. Nothing else may use them |

Gold is too light for small text on white: use `goldText`.

## Type

Public Sans for text, Merriweather (bold) for headings.

| Variant | Use |
|---|---|
| `h1` | The one page title, in the page band |
| `h2` | Section headings (`SectionHeading`) |
| `h3` | Card titles |
| `h4` | Titles in rows of a list |
| `body1` / `body2` | Text / details |

Use sentence case. Bill names keep their own capitals.

## Layout

A page is a band and then content:

```tsx
<PageBand title='Committees' description='…' eyebrow={…} actions={<Button/>}>
    <NavTabs label='Committee' tabs={[…]} />   {/* or a search box */}
</PageBand>
<PageContainer sx={{ py: 4 }}>…</PageContainer>
```

- Content is at most `PAGE_WIDTH` (1200px) wide.
- One `h1` per page, in the band. The US Code viewer is the exception: it is a
  reading tool, with the tree beside the text, and has no band.
- Detail pages (a legislator, a committee): lists of work on the left (`3fr`),
  facts about the subject on the right (`2fr`).
- A list of things that were passed, said or held on a day is rows with a thin
  rule, the link first and details in `body2` under it. Not cards, not chips.
- Separate things with space and thin rules. Use a card only for a thing you
  could pick up (a bill, a person). Never put cards inside cards.
- Two columns: `gridTemplateColumns: { xs: '1fr', md: '3fr 2fr' }`, with
  `minWidth: 0` on each column.

## Components

From `~/components/ui`.

| Component | For |
|---|---|
| `PageBand`, `PageContainer`, `SectionHeading` | Page structure |
| `BillRows` | A short list of bills, such as those a legislator sponsored |
| `NavTabs` | The pages of one bill, record and so on |
| `PartyTag` | A party. Always written out, never color alone |
| `StageMeter` | How far a bill has got: five bars and words |
| `LawTag` | A bill that became law |
| `CodeShelf` | The shelf. `scale` makes books taller with more changes |
| `ShelfStrip` | The shelf in a table row |
| `VoteBar` | A roll call by party. Write the numbers next to it |

```tsx
<PartyTag party='Republican' />
<StageMeter stage={2} label='Passed Senate' />
<CodeShelf lit={new Map([[26, { count: 134, label: 'Title 26: 134 sections', href }]])} scale />
```

MUI components are already themed; use them without restyling:

- **Buttons:** one `contained` button per view. `outlined` for the rest.
- **Links:** underlined in text and lists. Header, tabs and buttons are not.
- **Tables:** `Table` with a `TableHead`. Wrap in a box with `overflowX: 'auto'`.
  If a row is something to read (the bill list), stack its cells on phones
  instead, as `OmniSearch` does with `columns`.
- **Paper:** flat with a thin border. No shadows except menus.
- **Chips:** for topics and tags, not for status (use `StageMeter`, `LawTag`).

## Writing

- Headings say the finding: "It changed 249 sections across 16 titles".
- When there is no data, say what that means and what to do: "No results. Try
  fewer words, or take a filter off."
- Don't claim more than the data shows. Use "None found", not "None".

## Rules for every page

- Works at 390px wide without scrolling sideways.
- Color is never the only sign: add words, underline or a shape.
- Pictures built from boxes have a text equivalent (`aria-label` or text beside).
- Dates are formatted with `timeZone: 'UTC'`, so that they don't move a day.
- Names stored in capitals (titles of the US Code) are shown in title case.
- A button must do something. "Sign in to follow" signs in.

## Known gaps

- Dark mode.
- The US Code viewer and compare pages have the new colors and type, but their
  lists still use the old layout.
- The tracking, interests and admin pages have only the theme.
- Photos: legislators without one show a plain avatar.
- The bill list can't be sorted by the latest activity yet.

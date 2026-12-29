# Importing every US Code release and comparing them

Linear: [PAR-30](https://linear.app/mustyoshi/issue/PAR-30)

Status: plan, nothing built yet. Measurements are from 2026-12-29, using real archives
from uscode.house.gov and a throwaway Postgres 16 database.

## Summary

1. Fix what the importer silently loses, before importing 30 releases with it.
2. Import every release in full, and store a hash of each section's text.
3. Compare any two releases by joining on those hashes. No table of differences is
   needed, and consecutive releases are just the default choice.
4. Later, prune content whose hash also exists in an earlier release.

## 1. What can be imported

The site is in a "temporary format". `priorreleasepoints.htm`, which the importer reads,
is gone. `priorreleasepoints.html` replaces it, but lists only 12 releases.

More archives can be downloaded than are listed. 30 were found, from Public Law 119-73
(January 23, 2026) to 119-162not155 (December 17, 2026):

    73 73not60 83 84 87 88 90 93 94 95 99 100 102 102not101 103 108 110 111 117 118
    120 121 124 134 136 138 142 149 154 162not155

- Releases before 119-73 that were tried return 404, including 117-328 and others from the
  113th to 118th Congress. Names with exclusions ("not") can't be guessed
  reliably, so a few more may exist.
- Every release has a page, `download/119-<n>.html`, with its date.
- Each archive is about 108 MB, 3.2 GB in total. **They should be downloaded and kept
  soon**: the site has already dropped older ones, and a kept archive can always be parsed
  again.

## 2. What the importer loses today

The current importer was run on the oldest and newest of these releases. No title raised an
error in either: all 58 finished. The losses are silent.

| Problem | Size (newest release) | Cause |
|---|---|---|
| **Title 5 and Title 18 appendices have no sections** | 107 reorganization plans and 19 repealed sections (5A); 26 sections, 77 rules and 1 repealed section (18A) | See below |
| Title 11 and 28 appendices have headings but no rules | 230 and 238 court rules | Same |
| Text after a nested list is dropped | 9,580 `continuation` and 40 `proviso` elements, 2.7 million characters of law | Only the second and third child of an element are read |
| Combined entries such as "§§ 3, 4" are dropped | 678 sections, all repealed, omitted, transferred, renumbered or vacant | They have two identifiers in one attribute, which breaks the depth check |

The Title 50 appendix is also empty, but correctly so: it was eliminated and its file
contains only a note.

### Why titles 5 and 18 fail

`import_title` recognises a section by the shape of its identifier: exactly
`/us/usc/tXX/sYYY`. The appendices don't look like that.

- **5A**: its sections have no identifier at all, and its reorganization plans are
  `/us/usc/t5a/reorgPlan/1939/I`.
- **18A**: its sections are `/us/usc/t18a/pl/91/538/s1`, and its rules are `courtRule`
  elements such as `/us/usc/t18a/courtRules/Crim/rule1`.
- Their containers (`compiledAct`, `courtRules`, `reorganizationPlans`, `title`, `level`)
  aren't in the list of known levels.

Anything unrecognised is skipped without a message, so the title counts as imported.
Recognising them is not enough either: reorganization plans have no `num`, and
`recursive_content` assumes the first child is one.

## 3. Design

### 3.1 Parser

Split `import_title` into a parser that returns plain objects and a step that stores them,
so the parser can be tested without a database.

- Recognise containers and sections **by tag**, not by identifier depth. Sections are
  `section`, `courtRule`, `reorganizationPlan`, and a `level` that directly holds text.
  Ignore any inside `quotedContent` or notes.
- Find `num`, `heading`, `chapeau` and `content` by name. Store `continuation` and
  `proviso` as child rows in document order, as the bill importer does.
- Combined entries use their first identifier.
- Elements without an identifier get one built from their parent's plus their number or
  heading, never their position, so that it is the same in every release. Title 11A's rules
  (`/us/usc/ptI/rule1002`) get the missing `t11a`.
- After each title, compare the sections in the XML with those stored. A difference fails
  the title. This is what would have caught all of the above.

### 3.2 Schema

One Alembic migration, mirrored in `schema.prisma`. All columns are nullable, so existing
rows stay valid.

| Table | Column | Purpose |
|---|---|---|
| `usc_release` | `release_point`, unique | `119-162not155`; prevents importing one twice |
| | `congress`, `law_number` | Order. Two releases can share a date (73 and 73not60) |
| | `completed_at` | Only completed releases are used by anything |
| | `parser_version` | Only releases parsed the same way can be compared |
| `usc_section` | `content_hash` | The law's text, structure and headings |
| | `notes_hash` | Source credits and notes |
| | `occurrence` | A few sections appear twice under one identifier |

Plus an index on `usc_section (version_id, usc_ident)`.

The hash is taken before `<usccite>` tags are added, and excludes `usc_guid`: the site
generates new ones for every release. Every file differs between releases for that reason,
so comparing files or GUIDs doesn't work.

### 3.3 Import command

    python3 -m congress_parser.importers.releases --list
    python3 -m congress_parser.importers.releases --download-only
    python3 -m congress_parser.importers.releases --all
    python3 -m congress_parser.importers.releases --release 119-154 [--replace]

- Finds releases from the current and prior release pages, plus the 30 names above.
- Imports oldest first. A release that was interrupted is removed and imported again.
- Archives go to a folder set by an environment variable. It has to be a mounted volume,
  because `import.sh` runs containers with `--rm`.
- Rows are inserted in bulk, instead of one flush per row.

Expected cost, from the current importer: about 2.5 minutes and 420 MB per release,
so roughly 13 GB for all 30, somewhat more with the restored text.

### 3.4 Keep the back-fill from changing bills

**This has to ship before the first back-fill.** `find_or_create_bill` and `parse_archive`
take the release with the newest `created_at` as the law a bill is compared with. Importing
an old release would make it the base for every bill imported afterwards.

- One helper, "latest completed release", ordered by date and law number. Use it in
  `run_through.py`, `table3.py`, `chroma_uscode.py`, and the Flask and FastAPI code.
- `congress_fastapi` hardcodes version 1, release 1 and release 4. Replace those too.
  `GET /uscode/{title}/{section}` also indexes the section's name instead of its content
  (`section[0].usc_content_id`), so it can't work at all today.
- Bills that are already imported keep their base.

### 3.5 Comparing releases

A full outer join of two releases' sections on identifier and occurrence, keeping rows whose
hashes differ. With 28 simulated releases of 61,000 sections, it took 38 ms. So any pair
is as cheap as a consecutive one.

What a prototype found in real archives:

| | Added | Removed | Text changed | Only notes or credits changed |
|---|---|---|---|---|
| 119-154 to 119-162not155 | 3 | 0 | 11 | 19 |
| 119-73 to 119-162not155 | 84 | 19 | 308 | 507 |

In hillstack, with a new tRPC router:

- `/congress/uscode/compare?from=&to=`: two release pickers, defaulting to the newest and the
  one before it, and the changed sections grouped by title.
- Opening a section lines up both versions by identifier and highlights the changed words.
- Sections where only notes changed are listed as such, without the text (see decision 2).
- PR #176, still open, adds a US Code viewer. The comparison uses its own router and route
  so that either can be merged first.

### 3.6 Pruning later

Not part of this work, but this is what the hashes make possible:

- Keep each release's `usc_section` rows (15 MB per release). Delete the `usc_content` of a
  section when an earlier kept release has the same identifier and hash, and record which
  section holds the text.
- Between the two newest releases, that is all but 14 of about 61,000 sections.
- Never prune a release that bills use as their base: diffs point at its content rows.
- The new code reads a section's content through one function, so only that has to change.
- Importing only the changes is the same check, done before inserting.

## 4. Order of work

1. Parser, with tests cut from the real 5A, 11A, 18A, 28A and combined entries.
2. Migration, "latest completed release" helper, and its use everywhere.
3. Import command. Import all 30 into a throwaway database, and check the counts.
4. Comparison router and pages.
5. On the server: apply the migration, deploy, download the archives, import, and turn on the
   nightly check for new releases.

Steps 1 to 3 are one pull request, step 4 another.

## 5. Decisions

1. **Which release should new bills be compared with after the back-fill?** Proposed: the
   newest completed one. This moves new bills to 119-162not155, while bills already imported
   stay on their current base. Using the release in force on each bill's date is more
   accurate, but only possible from January 2026 on.
2. **Store the text of notes?** Proposed: not yet, only their hash. Notes and credits are as
   long as the law itself, so this would add very roughly 5 GB for 30 releases. Keeping the
   archives means they can be added later.

## 6. Not checked

- The production database: which releases it has, and its free disk space. A release already
  there can't be compared with new ones unless its archive still exists, because the old
  parser dropped text.
- The 28 releases between the oldest and newest were not all imported, only confirmed to
  download.

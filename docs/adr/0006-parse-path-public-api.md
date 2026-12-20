# ADR-0006: `parse_path` is public API — folder context is part of release parsing

- Status: accepted
- Date: 2026-08-17
- Scope: `packages/parser/` (`solarr-parser`); amends ADR-0001 Decision 4
  (companion functions) and clears the `_PATH_API` deferral in ADR-0001
  Decision 6's ledger; Decisions 1–2 amended by ADR-0010 to preserve path
  candidates while keeping the same primary resolution

## Context

29 corpus cases were registered `Deferred("path parsing is a future API
(parse_path); deferred, not rejected")` — the last structural deferral in the
corpus besides the scene-name predicate:

- `sonarr/path_parser_fixture::should_parse_from_path` (25) — a full file path
  in, season + episode out
- `sonarr/path_parser_fixture::should_parse_multi_episode_from_path` (2) —
  same, with a title and several episode numbers
- `sonarr/parser_fixture::should_parse_releasetitle` (1) — a path in, the
  release title out (the file name with its container extension removed)
- `sonarr/absolute_episode_number_parser_fixture::
  should_handle_ambiguously_named_anime_files_in_batch_release` (1) — two
  inputs, a release (folder) name and the ambiguous file inside it

Deferred cases count against the Phase 0 ≥99% exit gate (ADR-0001 Decision 6),
so the decision could not be postponed past the gate: either the API exists or
the cases leave the denominator by an out-of-scope amendment.

What the corpus actually demands is not a convenience wrapper. Roughly a third
of the cases are **unsatisfiable from the file name alone**:

| path | why the file name is not enough |
|---|---|
| `…\Series.Title.S01E01.720p.HDTV\ajifajjjeaeaeqwer_eppj.avi` | file name is junk; the folder is the release |
| `…\Series Title - 10x12 - … [SDTV]\Hours of Development.avi` | file name states no numbering at all |
| `…\Season 01\01 Pilot (1080p HD).mkv` | file states the episode, folder states the season |
| `Season 2\E05-06 - Episode Title HDTV-720p Proper` | file states episodes 5–6 but no season |
| `Series Title 921-928 […]\921.mkv` | `921` alone parses as a compact S09E21 marker |

That is a parsing rule about paths, not path manipulation a caller could do
for itself: a caller who split the path and called `parse()` twice would still
have to decide which half wins, which is exactly the hard part.

## Decision 1: `parse_path(path, hints=None) -> ParsedRelease | None` is public API

It joins the companion functions of ADR-0001 Decision 4. Same contract as
`parse()`: `None` for anything unrecognizable, never raises, no IO — the path
is a *string*, never touched on disk (PLAN.md §4.3's purity rule is not
negotiable for a function that takes something filesystem-shaped). Windows and
POSIX separators are both accepted, since the corpus states both for the same
release and a library consumer may be parsing paths from a remote download
client on the other OS.

The alternative — declare paths out of scope and let Phase 1's import pipeline
own the folder-context rules — was rejected on two grounds. Those rules are
release-name knowledge (what a season folder looks like, that a bare-numbered
file inside a batch is a member of the batch), so they would sit in the app
while every other piece of the same knowledge sits in the parser; and the
import pipeline is precisely the consumer PLAN.md Phase 1 names, so the parser
would ship missing the thing its first caller needs.

ADR-0010 later added `parse_path_candidates()`, and ADR-0011 replaced the
global hint parameter with a keyword-only, target-scoped
`context: TitleContext | None`. `parse_path()` remains exactly the first
candidate, so this decision's context-free resolution order is unchanged.

## Decision 2: folders contribute context, not text

> Amended by ADR-0010: the rules below still select the unhinted primary.
> `parse_path_candidates()` may retain other interpretations justified by the
> same named rules, but never concatenates folder and filename or exposes an
> unrestricted Cartesian product.

The obvious implementation — concatenate `folder + " " + filename` and parse
that — is what upstream falls back to, and the corpus rejects it. For
`Season 2\E05-06 - Episode Title HDTV-720p Proper` the concatenation drops the
second episode number, and for the anime batch it re-reads the whole published
range instead of the one file. So a folder is consulted for the two specific
facts it can state, and never merged into the name:

1. **A season folder supplies a season number.** A folder qualifies when
   naming a season is *all* it does (`Season 2`, `Season 2 - Total Series
   Action` — a full-season parse with a single season and no episode numbers).
   It applies only when the file name states no season of its own.
2. **A batch folder supplies title and identity for a bare-numbered file.** A
   folder that published a range of absolute numbers, plus a file named
   nothing but a number in that range, yields the folder's parse narrowed to
   that one absolute number.

Resolution order, first match wins:

1. batch member (folder range + bare-number file)
2. the file's own parse, when the file name states its own season
3. season from the folder + episode numbers from the file (its parsed numbers,
   else its leading bare number)
4. the file's own parse, if it numbered anything
5. the folder's parse, if it numbered anything
6. whichever of the two parsed at all, else `None`

Rule 2 sits above rule 3 deliberately: `Season 1\8 Series Rules - S01E01 -
Pilot` must not read its leading `8` as the episode.

The predicates live in `_path.py` as pure string helpers with no dependency on
`api.py`; `api.parse_path` orchestrates them. `_path.py` keeps its own copy of
the container-extension list rather than importing `_quality`'s, matching the
per-module duplication this package already uses for website-prefix regexes.

## Decision 3: `release_title` excludes the file extension

`ParsedRelease.release_title` is now the input name with a trailing *container*
extension removed (`Series.S01E02.Chained.Title.mkv` →
`Series.S01E02.Chained.Title`), for `parse()` as well as `parse_path()`. This
matches upstream, where `ParseTitle` strips the extension before recording the
release title, and it is what `should_parse_releasetitle` pins.

A trailing `.token` only counts when it names a known container — release names
end in all sorts of things that fit the shape (`…S02E15.720p`). Quality parsing
is unaffected: it receives the full name, so extension-derived quality
(`Detection.EXTENSION`) still works.

## Consequences

- The `_PATH_API` deferral is gone; deferred cases drop 59 → 30, all of them
  now in the `_SCENE_API` groups, which the next checklist item decides.
- Phase 1's import pipeline gets folder-context parsing for free, in the
  package where the knowledge belongs.
- `parse_path` is a second entry point that can drift from `parse`; the corpus
  is the guard — every path case asserts through the public function.
- The folder is consulted for two named facts only. A path stating something
  else in a folder (a year, a quality) is deliberately not read; adding a third
  fact requires corpus evidence, not intuition.

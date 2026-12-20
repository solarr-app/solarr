# ADR-0019: `ParseHints` goes live — `known_titles` anchors the title, `anime` is dropped

Status: superseded by ADR-0011 (2026-08-21; originally accepted 2026-08-18 as
ADR-0009, renumbered when the two development lines merged — 0009 is the
package index decision)
Amends: ADR-0001 Decision 4 (the "reserved, accepted today, unused" clause)
Closes: `docs/divergences.md` G-3 / D-16's open question

## Context

`parse(release_title, hints)` has accepted a `ParseHints(known_titles, anime)`
since ADR-0001 and ignored it (`del hints`). The parameter was reserved for
signature stability; PLAN.md §4.3 states the core as
`parse(release_name, hints)`.

Two things forced the question:

- **G-3** (`docs/divergences.md`), a real gap with no possible regex fix:
  `[Group] 3x3 Eyes - 01 [720p].mkv` parses as title `''`, season 3, episode 3 —
  the numeric-shaped title `3x3` is eaten as an `NxMM` marker. Names of this
  class (`3x3 Eyes`, and any title that *is* numbering-shaped) are ambiguous in
  isolation: nothing in the string says whether `3x3` is a title or a marker.
  Medusa resolves the whole class with `expected_title` — **data, the user's
  library** — not a smarter pattern. That is exactly what `known_titles` is for.
- Every release with `del hints` in it makes the reserved surface less credible.
  "Reserved" is only honest while it has a stated purpose; a field nobody can
  specify is dead weight that the next implementer has to guess at.

Deciding this is a public-API contract question because a hint **changes the
answer**: the same string parses differently depending on caller context.

## Decision

### 1. `known_titles` becomes live

When a `known_titles` entry matches a *prefix* of the release name, that span is
the title and is excluded from marker scanning. Contract, in full:

- **Matching is on `normalize_title` of both sides**, so the caller's library
  spelling (`3x3 Eyes`) matches the release spelling (`3x3.Eyes`, `3X3_EYES`)
  without the caller pre-normalizing. Reusing the published normalizer is
  deliberate: an alias store and the parser
  must key on the *same* normalization or the halves disagree.
- **Prefix only, at a token boundary.** A hint that matches somewhere in the
  middle of a name does not fire. A release name states its title first (after
  an optional bracketed fansub prefix, which is skipped); a hint matching
  mid-name is a coincidence, not an anchor.
- **Longest match wins**, so passing a whole library (`("3x3", "3x3 Eyes")`)
  behaves like passing the one right entry. Ties cannot occur — equal
  normalized forms are the same match.
- **The returned `title` is the caller's own string**, verbatim, not the span as
  spelled in the release. The caller asked to be anchored to a library title;
  handing back its own spelling is what makes the result joinable against the
  library it came from. Every title-derived field
  (`title_without_year`, `normalized_title`, `all_titles`) follows from it.
- **A hint claims to *be* the title, not to start it.** The anchor holds only
  if the masked name reads the hinted span as its *whole* title; a hint that
  covers part of the title span (`3x3` for `3x3 Eyes`) is inert, because
  extending it would be the parser inventing the rest.
- **Hints never invent and never remove.** No hint can turn a `None` into a
  parse or a parse into `None`: if the hinted reading does not come back with
  the anchored title, the answer is the unhinted answer. All raw-derived facets
  (quality, languages, release group, ids, hardcoded subs, `release_title`) are
  read from the original name, so a hint can only ever change *the title and the
  numbering that the title was stealing*.
- **`parse(name)` == `parse(name, ParseHints())` stays true**, and so does the
  wider statement the corpus depends on: with no matching hint, the code path is
  byte-identical to the unhinted one.
- **`parse_path` honors hints too**, passing them to both the file-name and
  folder-name parses. A caller with a library in hand has it for the whole path.

`parse_series_name`, `parse_scene_name` and the companion functions take no
hints: they answer questions about *how a name is spelled*, which no library
changes.

### 2. `ParseHints.anime` is dropped

The field is removed, not implemented and not left reserved.

- It has no upstream analogue (Sonarr's `ParseTitle` takes a string; numbering
  style is decided from the name), no corpus case, and no writable
  specification — "numbering-style preference when the name is ambiguous" does
  not say what happens when the preference contradicts the name.
- It is the wrong shape for the problem it was reserved for. The ambiguity
  hints resolve is *which span is the title*; once that is anchored, the
  numbering follows from the name. Medusa's fix for the anime classes is data
  (`expected_title`, scene exceptions), never a boolean mode.
- The asymmetry decides it: **adding a keyword field with a default to a frozen
  dataclass later is backward compatible; carrying an unspecified one is not
  free.** A future need can add `anime` (or something better shaped) in a minor
  release. Until then it is surface a consumer can set and be silently ignored.
- `solarr-parser` 0.1 is not published yet at the time, so removing
  it costs no consumer anything.

`ParseHints` itself survives as the extension point — the parameter, not the
field, is what ADR-0001 reserved for signature stability.

## Consequences

- G-3 is closed *for names whose title the caller knows*. Unhinted behaviour is
  unchanged and still wrong for `3x3 Eyes` — that is not a bug to fix later, it
  is the honest answer to an ambiguous string with no context, and it is what
  keeps the 2,507 upstream corpus cases (all unhinted) byte-stable.
- Hint-fired parses are pinned by package tests
  (`packages/parser/tests/test_parse_hints.py`), not corpus cases: the corpus
  tree is a byte-faithful extraction of upstream fixtures, and upstream has no
  hints concept to extract. Same treatment as G-1 and G-2.
- The Phase 1 import pipeline gains the seam it needs for library-anchored
  matching without the parser taking IO (D-16 stands: the *caller* does the
  lookup and passes strings in).
- ADR-0001's "`ParseHints` may sit unused for a while" consequence is retired.
- Documented cost of the "caller's own string" rule: a caller passing an alias
  gets the alias back, not the release's spelling. That is the point (it joins
  against the library), but it means `title` is no longer strictly a substring
  of `release_title` when hints fire.

# ADR-0007: scene-name and possible-special predicates are public API

- Status: accepted
- Date: 2026-08-17
- Scope: `packages/parser/` (`solarr-parser`); amends ADR-0001 Decision 4
  (companion functions) and clears the last deferral in ADR-0001 Decision 6's
  ledger (`_SCENE_API`)

## Context

30 corpus cases were registered `Deferred("scene-name predicate is not yet
public API")` — the last structural deferral in the corpus after ADR-0006
resolved path parsing:

- both projects' `scene_checker_fixture::should_return_true_for_scene_names` /
  `should_return_false_for_non_scene_names` (21) — a title in, a bool out
- `radarr/scene_checker_fixture::should_correctly_parse_scene_names` (4) — a
  decorated title in, the scene name it contains out
- `sonarr/is_possible_special_episode_fixture` (5) — a title in, a bool out

Deferred cases count against the Phase 0 ≥99% exit gate (ADR-0001 Decision 6),
so this had to be decided rather than postponed: either the API exists or the
cases leave the denominator by an out-of-scope amendment.

Both predicates answer questions about a *release name*, from the name alone,
with no library and no IO — the same shape as everything else this package
publishes. Neither is derivable by a caller from `parse()`'s output:

- `parse()` deliberately does not record *how* a name was spelled. It reads
  `S08E05 - Virtual In-Stanity [WEBDL-720p]` and
  `Series.Title.S08E05.720p.WEB-DL-GC` into the same release, which is its job.
  Scene-ness is exactly the distinction it erases.
- "possible special" is a statement about ambiguity — the release said
  something (`Special`, `E00`) that means its numbering may not identify the
  episode. A caller reconstructing it would have to re-scan the raw name for
  the very words the parser already understands.

## Decision 1: three companion functions

Joining ADR-0001 Decision 4's companion set:

```python
parse_scene_name(title: str) -> str | None
is_scene_name(title: str) -> bool
is_possible_special_episode(title: str) -> bool
```

`parse_scene_name` is the primitive and `is_scene_name` is `is not None` over
it — the Radarr fixture asserts the *name* and both projects assert the bool,
and one implementation must answer both or they can drift. Same contract as the
rest of the package: pure, never raises, `None`/`False` for anything
unrecognizable.

The alternative — declare scene-ness an app concern, since its consumer is
download-client bookkeeping rather than parsing — was rejected because the
answer is made entirely of release-name knowledge (what a numbering marker
looks like, what quality looks like, where a group signs). Splitting it out
would put a second, drifting copy of that vocabulary in the app.

## Decision 2: a scene name is a shape, not a vocabulary

`title . marker . <anything> - group`, with no whitespace anywhere, where
`marker` is `S04`/`S04E17` for TV or a 4-digit year for a movie, and quality is
stated somewhere in the middle. Every part is mandatory.

That is the whole rule because the corpus's negatives are each this shape with
exactly one part removed — the fixtures say so in their own `Description`
fields (`no group`, `no series title`, `no quality`, `no episode`) — never a
different shape. Two consequences worth stating:

- **Whitespace is disqualifying on its own.** `S08E05 - Virtual In-Stanity
  [WEBDL-720p]` is a renamed file; the scene does not ship spaces.
- **Quality is checked by calling `parse_quality`, not by a token list.**
  Quality has no fixed position in the name, and `_scene.py` duplicating
  `_quality.py`'s vocabulary would be two tables to keep in step. A name
  `parse_quality` reads neither a source nor a resolution out of
  (`Series.Title.S04E17-DIMENSION`, `Some.Movie.2..2013.German.DTS.DL-Pate`)
  states no quality.

## Decision 3: delivery decorations are stripped, not rejected

`parse_scene_name` normalizes before it decides: full-width brackets folded to
ASCII (`【720p】` → `[720p]`), a trailing container/`.nzb`/`.torrent` extension
removed, a trailing underscore removed. A scene release stays the same release
after a download client renames the file it arrived in, so these must not make
the answer `None` — and the normalized form is what
`should_correctly_parse_scene_names` pins as the return value.

## Decision 4: "possible special" stays a possibility

Two signals, either sufficient: the `E00` slot upstream reserves for specials,
and the word *special* stated by the release but absent from the parsed series
title. The second half of that is the whole content of
`IsPossibleSpecialEpisode_should_be_false_for_Special_in_title`:
`Big.Special.Show.S05.HDTV.x264-2HD` is a series *called* that.

It is deliberately not a verdict, and it is deliberately a function rather than
a `ParsedRelease` field: the field would be meaningless on every movie parse,
and ADR-0001 keeps `ParsedRelease` data the parser *read*, not conclusions
drawn from it. Consumers answer it properly by searching episode titles.

## Consequences

- The `_SCENE_API` deferral is gone and **deferred cases reach 0** — the last
  gate condition of ADR-0001 Decision 6 besides the pass rate itself. Corpus
  accounting is now 2,586 = 2,507 mapped + 0 deferred + 79 out-of-scope.
- New `scene` category, 30/30.
- `parse_scene_name` is a fourth entry point beside `parse`, `parse_path` and
  `parse_series_name`; it shares no code with `parse` (it must not — it answers
  a question `parse` erases) but does share `parse_quality`, so the quality
  vocabulary stays single-sourced.
- The shape rule is stricter than upstream's regex in one respect we have no
  corpus evidence against: a scene name with no group is rejected outright
  rather than partially accepted. If a real name ever contradicts that, it is a
  corpus gap, not a rule to loosen by intuition.

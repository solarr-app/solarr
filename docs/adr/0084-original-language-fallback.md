# ADR-0084: A release that names no language is in its title's original language

Status: accepted (2026-12-26).
Scope: the language custom formats and a profile's required language judge.
Builds on: ADR-0011 (origin country), ADR-0022 (profiles and custom formats),
ADR-0029 (stored metadata).
Issue: [#33](https://github.com/solarr-app/solarr/issues/33).

## Problem

A language condition saw only the languages a release name states, and most
names state none. TRaSH's *Anime Dual Audio* requires a dual-audio tag and
Japanese, Chinese or Korean, so `[Group] Example Show - S01 [BD 1080p][Dual Audio]`
never matched and fell below the guide's minimum score.

## Parity

Read 2026-12-26 on `develop`. Sonarr's and Radarr's `AggregateLanguages` are the
same rule: when no language, or only `Unknown`, was parsed, the release is in
the series' or movie's `OriginalLanguage`. Custom formats judge that result, as
does Radarr's profile language (`DecisionEngine/Specifications/LanguageSpecification`).
Sonarr's profiles have no language. Import starts from the same original language
(`AggregateLanguage`).

## Decision 1: the policy supplies the language

`ReleaseContext.languages` is what a condition tests: the languages the name
states, or the title's original language when it states none. `DecisionPolicy` is
built per target and supplies that language to everything it judges: searches,
RSS sync, manual search, present files, the import check and file naming. No
caller passes it, so a release and its imported file cannot disagree.

A title without a known original language is judged by the name alone, as before.
The parser is unchanged and still reports `unknown`.

## Decision 2: a profile's required language follows the same rule

As Radarr does. A profile requiring English now accepts an unnamed release of an
English film, and still refuses one of a Japanese film.

## Decision 3: the language is read from the stored metadata

`target_metadata` already holds `original_language` for every kind, so there is
no new column and no media-type branch. Providers state it as an ISO 639 code
(TMDB, TVDB) or an English name (TVmaze); the host reads both, and one it cannot
map is not known.

Films have it already. A series gains it on its next metadata refresh, scheduled
within 30 days or run by hand; until then it is judged as before. A refresh whose
provider states no language keeps the held one.

Rejected: a `tv_targets.original_language` column beside `original_country`
(movies would need one too, and the stored document would state the same fact
twice). The country has a column because the TV module matches titles with it.

## Decision 4: the format tester finds the title

As Sonarr's and Radarr's tester, it looks the name up in the library. When exactly
one title matches and the name states no language, it judges with that title's
language and names both in `assumed_language`. With none or several, it judges the
name alone.

## Not included

- The `original` marker a German `DL` name carries is not resolved to the title's
  language, and a condition or profile asking for `original` still tests only
  that marker. Upstream resolves both.
- Upstream's per-indexer languages for `MULTi` releases: Solarr has no such setting.

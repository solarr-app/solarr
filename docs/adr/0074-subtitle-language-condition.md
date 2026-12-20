# ADR-0074: Subtitle language as a custom-format condition

Status: accepted (2026-11-11).
Builds on: ADR-0001 (parser public API), ADR-0022 (profiles and custom formats),
ADR-0028 (custom-format surfaces), ADR-0025 Decision 6 (unprojected records).

## Problem

The anime profile grabbed a `[Sub. Español]` fansub (dogfood finding
R04: the anime profile grabbed a Spanish-subtitled fansub).
No profile could say which subtitle languages were wanted, and the parser did
not read them.

## Parity

Neither upstream application has a subtitle condition. The Sonarr and Radarr
custom-format specifications are release title, release group, language
(audio, with *except language*), indexer flag, source, resolution, size, and
release type (Sonarr) or edition, quality modifier and year (Radarr). Upstream
users express a subtitle language as a `ReleaseTitleSpecification` regex: the
TRaSH French guide's *VOSTFR* format is `\b(VOST.*?FR(E|A)?)\b` and
`\b(SUBFR(A|ENCH)?)\b`. Solarr already supports that; a regex per language per
spelling is what the finding showed nobody maintains.

## Decision 1: the parser reads subtitle languages

`ParsedRelease.subtitle_languages` is the tuple of languages a name states for
its subtitles: a language beside a subtitle word (`Sub. Español`, `Eng Subs`,
`Sub ITA ENG`), glued to one (`SubESP`, `KORSUB`), or the `VOSTFR`/`VOSE`
shorthand. `Language.UNKNOWN` means subtitles named without a language
(`MultiSub`, `Subbed`). Empty means the name says nothing about subtitles.
Audio `languages` are unchanged, so the corpus contract is untouched.

The reading is deliberately conservative: only the one word in front of a
subtitle word counts, and `<language> Subbed` reads as unknown, because
`Japanese Subbed` names the audio as often as the subtitles.

## Decision 2: a native `subtitle-language` specification kind

One new `SpecificationKind`, parameters `language` and `others_only`
(`"true"`/`"false"`, absent reads as false):

- plain: the release names subtitles in `language`;
- `others_only`: the release names subtitles and none in `language`. Unknown
  subtitles (`MultiSub`) are not "only others".

A profile then prefers a language by scoring the plain form, penalises
releases naming only others by scoring the second, and requires a language
through the existing minimum custom-format score. No profile field was added:
the score arithmetic, the manual-search verdict and the format tester all
already explain custom formats.

Rejected: a profile-level "wanted subtitle languages" list (a parallel policy
the format tester and score explanation would not cover); upstream-style
*except language* semantics (penalises `Sub ITA ENG` for wanting English);
synthesising a release-title regex (cannot state "none of them").

## Decision 3: the compatibility surfaces leave the format out

Upstream has no implementation to answer the condition with. A format holding
one is absent from `/{surface}/api/v3/customformat` and from a quality
profile's `formatItems`, for ADR-0025 Decision 6's reason. A profile write
through a compat surface keeps the score of a hidden format, since the client
was never shown it. Export reports the condition as the `native-only` loss.

Accepted deviation: an import webhook or queue row may still name such a
format by the id the projection allocated for it.

## Decision 4: a refused score names its formats

The minimum-score refusal now reads `custom-format score -10000 (formats
other-subs) is below …`, so a manual search says which format refused the
release, as an accepted one already did.

# ADR-0003: absent scalars translate at the adapter boundary (`0`/`""` ⇄ `None`)

- Status: accepted (user decision, "fix everything" review session)
- Date: 2026-08-17
- Scope: `packages/parser/tests/corpus_map.py` adapters
  (`_german_movie`, `_anime_group_and_hash`; joins the pre-existing
  `edition or None` precedent in `_german_movie`); no fixture edited, no
  parser behaviour changed

## Context

Upstream's C# result types are total: a movie with no stated year carries
`Year == 0`, an anime release with no CRC carries `ReleaseHash == ""`. The
corpus fixtures transcribe those literals faithfully (`year: 0` in
`radarr/parser_fixture::should_parse_german_movie` ×7, `hash: ''` in
`sonarr/anime_metadata_parser_fixture`).

`ParsedRelease` deliberately uses optional fields instead
(ADR-0001): `year: int | None`, `release_hash: str | None`. "Absent" has one
spelling, `None` — never a second in-band zero value a consumer must know to
treat as missing. `docs/divergences.md` D-3 records the resulting 7-case
failure and PROGRESS has recommended the boundary translation since
2026-08-16; this ADR makes the decision.

## Decision

The **adapter** is where the two conventions meet, so the adapter translates:
an upstream expected scalar whose falsy value means "absent" is folded to
`None` on the expected side (`case["year"] or None`, `case["hash"] or None`)
before comparing against the optional field. The fixtures stay verbatim
upstream (language-neutral, consumable by projects with either convention);
the parser keeps single-spelling optionals.

This is a *representation* mapping only. An adapter may never fold a real
disagreement about parsed content this way — that is what `DIVERGENT_CASES`
(ADR-0005) is for.

## Consequences

- The 7 german-movie cases and the empty-hash anime cases assert for real;
  D-3 closes. Mapped-case rate: 2,505/2,507 (the remainder is D-1/D-2,
  ADR-0005/ADR-0008).
- `_release_hash` in `_absolute.py` was corrected to return `None` (it
  returned `""`, upstream's convention, leaking exactly the two-spellings
  defect this ADR exists to keep out of the public surface).
- Divergence write-up entry D-3 is resolved by this ADR and should say so on
  its next edit.

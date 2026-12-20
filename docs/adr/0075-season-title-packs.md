# ADR-0075: Season-title packs

Status: accepted (2026-11-11).
Builds on: ADR-0001 (parser public API), ADR-0010 (interpretation
candidates), ADR-0011 (target-scoped contexts), ADR-0061 (season searches and
packs). Amends D-15 in `docs/divergences.md` (public functions upstream does
not expose as such).

## Problem

An anime season pack is often named by the season's own title with no
numbering at all (`[Group] Series Title Curse (BD 1080p)`). The parser read
nothing in such a name, and five upstream fixture groups (18 cases) stayed
deferred. Upstream reads these with `ParseSeasonTitle`, only when `ParseTitle`
fails, and takes the season from the scene mapping the title matches.

## Decision

1. `solarr_parser.parse_season_title(name)` is a pure public function ported
   from upstream. Its result is a `ParsedRelease` whose `episodes` has
   `is_full_season` and the new `is_season_title`, and no numbers.
2. It is not a `parse_candidates` candidate. Almost any name reads this way,
   and the corpus requires `parse()` to keep refusing these names.
3. The claim coordinator asks for it for release names only, never paths, and
   only when the neutral candidate parse reads nothing. The reading joins each
   target's view; the coordinator holds no media rule.
4. The TV module claims the season of the season-scoped alias that equals the
   title. It claims nothing when the title has no season, or when another
   series binds the same title: that series reads no season in the name and
   would make no claim, leaving this one the only claimant of what may be the
   other's release.
5. Beyond upstream, the reading is refused for the extras a batch ships beside
   a season (`Movie`, `SP01`, `NCED01`, `PV`, `Menu`, `Recap`, `Extras`,
   `Bonus`, `Vol. 1`), which upstream would claim as the whole season.

## Rejected

- A candidate reading in `parse_candidates`: breaks the corpus and floods the
  candidate set.
- Turning the context-anchored title-only reading into a pack: it skips
  upstream's extra and leftover-bracket guards.
- Applying it to paths: not upstream, and it would let a folder name decide
  what a file replaces at import (an earlier failure).

## Consequences

- No corpus case remains deferred: 2,569 mapped, 2,567 passing, the two known
  divergences unchanged.
- Season names come only from aliases a person entered or a Sonarr database
  import carried, so the alias editor (`/api/v1/series/{key}/aliases`) is what
  makes this reachable. Per-episode scene numbering is not part of this.
- A season search still asks indexers for `<alias> S02`; whether an indexer
  returns an unnumbered name for that is unverified.

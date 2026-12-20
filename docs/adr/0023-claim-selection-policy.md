# ADR-0023: module-owned claim selection

- Status: accepted
- Date: 2026-08-22
- Scope: how consumers choose among several valid claims of one target for one
  release
- Amends: nothing — fills the decision ADR-0015 Decision 3 explicitly deferred
- Builds on: ADRs 0011, 0015, 0022

## Context

ADR-0015 Decision 3 made claims target-local, atomic, and **unranked**
(`frozenset[MediaClaim]`), and deferred selection: "selection policy is a
later application decision and must not use module registration order or
parser candidate order."

Phase 1D dogfooding on a real library produced the evidence that decision was
waiting for. `[Erai-raws] One Piece - 1174` resolves against the One Piece
target to two valid claims: the season-episode reading (S11E74 — the series
really has an episode 74 in season 11) and the absolute reading (1174 →
S23E19). Both obey every ADR-0015 invariant. The library record knows which
one is meant: the series imported with
`preferred_shape=ABSOLUTE_EPISODE`, and nothing consumed it.

The concrete hazard is in acquisition. `AcquisitionService.start` filtered
claims to those covering exactly the requested items and then took
`matching[0]` — an arbitrary element of a `frozenset`. Worse than the
nondeterminism: an acquisition *for* S11E74 would accept the `1174` release,
because the season-episode claim genuinely covers the requested item. The
release is evidence for a different episode; only the target's numbering
preference can say so.

## Decision 1: selection is module-owned and deterministic

The media-type module protocol gains one method:

```python
def select(
    self, target: LibraryTarget, claims: frozenset[MediaClaim]
) -> tuple[MediaClaim, ...]: ...
```

It returns the given claims of that one target ordered best-first,
deterministically. The first element is the module's reading of the release.
Core and consumers never inspect interpretations to rank them — the knowledge
of what a series or movie prefers is exactly what ADR-0015 put inside the
module.

Modules rank with their own record data:

- **TV**: a claim whose interpretation matches the record's
  `preferred_shape` outranks one that does not. With no preference, the
  season-episode reading outranks the absolute reading (upstream standard
  behavior). Shape predicates are the structural ones ADR-0011 defined,
  restated over `ParsedRelease` fields inside the module — the parser keeps
  no public predicate, and the module owns what "matches" means for its
  records.
- **Movie**: a claim naming one of the record's declared editions outranks
  the default-item claim; otherwise claims are equivalent.

Every ranking ends with one deterministic tiebreak — the sorted item keys of
the claim — so equal-rank claims still order stably. Registration order and
parser candidate order remain forbidden inputs, as ADR-0015 required.

## Decision 2: coordinator output stays unranked

`ClaimCoordinator` keeps returning `frozenset[MediaClaim]`. ADR-0015's
structural statement — the coordinator has no global preference — survives
unchanged. Selection is a separate, explicit act by a consumer holding the
owning module, not a property of resolution. Presentation surfaces (CLI/API
`resolve`) keep showing every claim; they may sort for display but gain no
selection semantics.

## Decision 3: acquisition accepts only the preferred reading

`AcquisitionService.start` replaces the "any claim covers the wanted items"
filter with: select the target's claims, and accept the release only when the
**first** selected claim covers exactly the requested items. Its
interpretation is the one the decision policy grades.

A release whose preferred reading claims different items is rejected with a
reason naming those items, alongside the existing rejection reasons. The One
Piece hazard becomes a recorded rejection: searching for S11E74, the `1174`
release's preferred reading is S23E19, so it is rejected as evidence for
another episode rather than accepted because a lesser reading fits.

## Consequences

- The module protocol grows by one method; the third-party-module bar
  (ADR-0015) now includes providing a deterministic `select`.
- Anime acquisition stops being wrong-by-luck on absolute-numbered releases;
  the same mechanism serves dated (daily) series for free.
- Future consumers that must pick one reading (RSS matching, automatic
  import of unrecognized files) have one sanctioned door instead of each
  inventing a ranking.
- Not decided here: cross-target selection (two *different* targets claiming
  one release stays a genuine ambiguity for the caller), and scene-season
  numbering conversion (Bleach TYBW; a mapping capability, not a ranking
  one).

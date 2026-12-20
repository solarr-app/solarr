# ADR-0017: make the stored library usable before acquisition

- Status: accepted; Phase 1C.1 implemented and qualified
- Date: 2026-08-20
- Scope: Phase 1 sequencing, native library CLI, record lifecycle, and Prowlarr order
- Amends: PLAN.md Phase 1C and ADR-0014 Decision 3
- Builds on: ADRs 0015–0016

## Context

Phase 1B proved migrations, durable owner-specific records, and parser-backed
claims, but its executable always inserts two compiled fixtures. A user cannot
manage a library or carry it between invocations. Proceeding directly to a
Docker acquisition demo would compound more invisible infrastructure before
Solarr has a useful observable boundary.

Prowlarr sync was named in the Phase 1 exit criteria but not assigned to an
early artifact. Leaving it among Phase 1D "remaining integrations" postpones
the project's primary interop promise and makes the acquisition tracer choose
an indexer configuration path without evidence from Prowlarr.

## Decision 1: split Phase 1C into ordered artifacts

> **Amended by ADR-0018:** Phase 1C.2 is now split into an architecture
> decision, a plugin-host tracer, and the Prowlarr sync tracer. The public
> `Indexer` seam and long-running host precede compatibility endpoint work.
>
> **Amended by ADR-0020:** Phase 1C.3 now executes before Phase 1C.2c and
> searches through a natively configured Torznab/Newznab instance instead of
> "the synced indexer configuration". Slice IDs are unchanged.

Phase 1C proceeds as:

1. **1C.1 — native library CLI:** transactional create, read, full-aggregate
   update, and delete for movie works and series records in a persistent SQLite
   database, plus neutral parsing and library-backed name/path resolution;
2. **1C.2a — server/plugin-host decision (added by ADR-0018):** decide the live
   process, public plugin seam, built-in path, and CLI ownership before adding
   another writer or compatibility route;
3. **1C.2b — plugin-host tracer (added by ADR-0018):** prove the long-running
   host, first `Indexer` contract, same-path built-in/external adapters, and
   server-backed stateful CLI behavior;
4. **1C.2c — Prowlarr sync (renumbered by ADR-0018):** characterize current
   Prowlarr application-sync traffic, persist the received indexer
   configuration, and prove the smallest compatible sync surface against a real
   or controlled Prowlarr instance; and
5. **1C.3 — minimal acquisition:** search for one stored movie and one stored
   episode through the synced indexer configuration, send them to one download
   client, and import and rename them in Docker.

The Prowlarr contract is deliberately not specified in this ADR. Its
implementation, now Phase 1C.2c, begins at current Prowlarr source and observed
network traffic because guessing Sonarr/Radarr compatibility endpoints would
violate Principle 1.

## Decision 2: CLI records are complete claim-ready aggregates

The Phase 1C.1 CLI writes the same complete immutable `MovieRecord` and
`TvRecord` aggregates validated by the Phase 1A modules:

- a movie has one default edition and may have additional named editions;
- a series command supplies one or more canonical season/episode locators; and
- update replaces the whole target aggregate atomically rather than exposing
  partially valid child-row mutation.

This is intentionally a narrow pre-metadata interface. A series with no
episodes is not yet claim-ready and remains unrepresentable. The metadata slice
will add a staging/refresh lifecycle when it can demonstrate how a target moves
from an external identifier to a populated episode catalog. Phase 1C.1 does not
weaken the Phase 1A invariant merely to make a placeholder row writable.

Target keys are explicit user input. The CLI does not invent title/year slug
identity before remake, alias, and provider-ID reconciliation policy exists.

## Decision 3: stable JSON is the first native interface

The `solarr` console command accepts a database path and exposes `movie` and
`series` add, show, list, update, and remove commands. Successful reads and
writes emit stable JSON to stdout. Usage and validation failures use non-zero
exit status and stderr. This JSON contract is small enough to script and gives
the later native API a concrete behavior to preserve without claiming that the
temporary argument grammar is a stable public API.

`solarr parse NAME` exposes every neutral `parse_candidates()` interpretation
without requiring a database. `resolve NAME` and `resolve-path PATH` load both
stored media modules and use the unchanged `ClaimCoordinator`; repeated
`--target OWNER/KEY` values provide exact scoped provenance. Their JSON keeps
the ordered neutral interpretations separate from the unordered target-local
claims and includes the exact item keys and full interpretation evidence for
each claim. Claims that cover the same items through distinct interpretations
remain distinct.

Phase 1C.1 keeps the Phase 1B tracer as a qualification artifact but makes
`solarr` the user-facing command. It does not introduce FastAPI, metadata
providers, monitoring policy, or compatibility endpoints.

## Decision 4: writes remain aggregate transactions

Create inserts one validated aggregate. Update validates its replacement,
deletes the existing target, and inserts the replacement within the same
transaction so readers see either complete version. Delete relies on enforced
SQLite cascades and is exact by `(owner, target key)`.

The CLI opens one transaction per invocation. WAL mode and a busy timeout are
enabled when the library engine connects. A long-running service still needs
the PLAN.md single-writer queue before it accepts concurrent write requests;
the short-lived CLI does not pretend to be that service.

## Rejected alternatives

1. **Proceed directly to acquisition with fixture seeding.** It demonstrates
   adapters but still gives users no library they can manage.
2. **Pull the full native API and metadata stack forward.** That turns one
   tracer into most of Phase 1D and obscures which lifecycle decision each
   dependency enables.
3. **Allow empty series targets.** The current module cannot expand or validate
   them, so persistence would contain records that cannot cross the proven seam.
4. **Patch individual aliases, editions, or episodes.** Fine-grained mutation
   creates intermediate invalid states and is unnecessary before a concurrent
   service or metadata refresh exists.
5. **Specify Prowlarr endpoints from memory.** Compatibility is an observed
   contract and must be characterized from its current source and traffic.

## Acceptance gates

- A fresh CLI database migrates automatically.
- Separate invocations create and read one movie and one series.
- Neutral parsing exposes the complete public parser evidence without a database.
- Discovery, exact scope, ambiguity, edition, episode, and path resolution run
  against records reloaded from SQLite and preserve every claim.
- Update replaces each complete aggregate and changes claim resolution.
- Remove cascades through every owner-specific child table.
- Duplicate, missing, malformed, and cross-kind targets fail without partial
  writes.
- WAL mode is observable on the created database.
- The existing claim, parser-import, and owner-branch architecture tests stay
  green.
- Full local qualification and the executable transcript were recorded before Phase 1C.2b implementation begins.

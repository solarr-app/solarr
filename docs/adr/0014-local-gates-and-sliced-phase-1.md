# ADR-0014: use local gates and deliver Phase 1 as vertical slices

- Status: accepted (user decision)
- Date: 2026-08-20
- Scope: repository qualification, PLAN.md Principles 2 and 7, the media-model
  design gate, and Phase 1 sequencing
- Amends: ADR-0013 section 4 while repository CI is deferred

## Context

Phase 0 proved that the parser can be qualified independently with strict corpus
tests, type checking, linting, artifact inspection, a clean installation, and a
public-import smoke test. Those checks are currently run locally and their
evidence was recorded in the status log at the time. The repository has no hosted CI
configuration, although PLAN.md described several checks as if CI already
enforced them.

The first Phase 1 task is now a public-interface-only parser consumer, but the
rest of Phase 1 still groups the unified model, storage, policy, integrations,
the complete acquisition loop, migration, native interface, CLI, and
dogfooding into one delivery bucket. Its media-model design gate also appeared
at the end of that bucket even though a failed hostile-scenario walkthrough
would invalidate much of the preceding implementation.

This contradicts the project's ordered principles. The unified media model is
the thesis that Phase 1 must test, while “ship small, ship real” requires useful
evidence before the whole headless application exists.

## Decision 1: local gates are authoritative for now

Repository gates remain local. No hosted CI workflow is required at this stage,
and PLAN.md must not describe unimplemented CI enforcement as current fact.

Before a slice is accepted, a human or supervised task runs its declared local
checks from a clean worktree and records the exact evidence.
Implementing-agent self-report, checklist exhaustion, and historical green
results are not substitutes for that run. The baseline repository checks are:

- relevant focused tests followed by the full test suite;
- strict basedpyright;
- Ruff lint and format checks;
- `uv lock --check`; and
- artifact or integration checks named by the slice.

Hosted CI is reconsidered before public announcement or when external
contribution volume makes local qualification an unreliable seam. Adding it
will be a separate decision; this ADR neither designs nor prohibits it.

Until then, ADR-0013's requirement that “authoritative project checks and CI”
decide acceptance is read as “authoritative local project checks.” Its
prohibitions on automatic merge, publication, external mutation, and changes
to a human worktree remain unchanged.

## Decision 2: the media-model proof is the Phase 1 entry gate

Before substantial schema, storage, plugin, or acquisition implementation, walk
these hostile scenarios through one proposed media-type module interface:

1. anime absolute numbering with scene exceptions;
2. a movie multi-edition library; and
3. a daily show.

The walkthrough must show how media-type modules create target-scoped parser
context, make media-type claims, and expand monitored groups while the core
only coordinates ordinary claims and items. Any `if tv`, `if movie`, equivalent
kind switch, or media-specific field leaking into core fails the gate and
requires redesign before implementation continues.

The walkthrough is design evidence, not proof by itself.

> Amended by ADR-0015: its public-parser scenario table records the walkthrough
> and expected claims. Phase 1A first characterizes that evidence with an
> executable probe, then implements and exercises the accepted interface in
> permanent tests through pure in-memory movie and TV modules. Phase 1B proves
> the same seam again against SQLite-backed lookup and persistence.

## Decision 3: Phase 1 has four independently verifiable slices

Phase 1 retains both movie and episode support from the start, because proving
their unification is its purpose. It is delivered in this order:

### Phase 1A — parser consumer and media-claim seam

- In order: characterize the parser through public `solarr_parser` package-root
  exports; complete the hostile-scenario walkthrough and accept the claim seam;
  then implement the smallest pure in-memory movie and TV modules needed to
  make claims without media-kind branches in core (ADR-0015).
- Exercise neutral discovery and target-scoped movie, conventional episode,
  absolute-numbered, ambiguous, and path interpretations.

**Exit evidence:** ADR-0015's complete scenario table, invalid-state invariant
tests, parser-public-import and owner-branch AST gates, a third fake module, and
the baseline local gates.

### Phase 1B — SQLite-backed library tracer

- Persist one movie-work target with edition items and one series target with
  episode items, including the module-owned lookup data used by the Phase 1A
  seam.
- Resolve parser candidates against both targets through that seam.
- Exercise real SQLite migrations from an empty database.

**Exit artifact:** a local CLI or equivalent executable tracer can create the
database, add both targets and their items, evaluate representative releases,
and display the resulting claims without private parser imports or core
media-kind branches.

### Phase 1C — minimal acquisition tracer

> Amended by ADR-0017: Phase 1C now has three ordered tracer bullets—native
> library CRUD, Prowlarr sync, and minimal acquisition—so the first observable
> workflow is not deferred behind acquisition plumbing.

- Add the smallest useful indexer and download-client adapters.
- Run one movie and one episode through search, decision, grab, import, and
  rename using SQLite.
- Implement only the quality and custom-format behavior required by those two
  paths.

**Exit artifact:** a Docker-run headless application completes both paths
against real or deliberately controlled external systems, with recorded local
acceptance evidence.

### Phase 1D — headless breadth and dogfooding

- Expand profiles and custom formats.
- Add the remaining Phase 1 indexer and download-client adapters.
- Add Sonarr/Radarr database importers, native interface, and CLI breadth.
- Dogfood the headless application on maintainers' real libraries.

**Exit artifact:** the Phase 1 headless application satisfies its audited
workflow checklist and runs in Docker on a real library.

A later slice may refine an earlier interface when evidence demands it. It may
not pull later breadth forward merely because that feature already appears in
the Phase 1 roadmap.

## Rejected alternatives

1. **Keep one undivided Phase 1.** The opening tracer would be small, but no
   intermediate gate would stop schema, integration, and migration breadth from
   accumulating before the unified model is proven.
2. **Run the media-model gate at Phase 1 exit.** This maximizes the cost of the
   redesign the gate exists to trigger.
3. **Implement TV first.** It shrinks initial work but postpones the central
   proof that movie and episode workflows share a media-agnostic core.
4. **Require hosted CI before Phase 1.** Hosted automation does not strengthen
   the product seam beyond the qualified local gates yet, and it would add
   process machinery before the application has representative work.
5. **Treat the hostile-scenario walkthrough as sufficient.** Paper design can
   reject obvious leakage but cannot prove claim behavior. Phase 1A must
   exercise the pure interface in code, then Phase 1B must exercise it again
   with persistence.

## Consequences

- Phase 1 can begin without CI configuration, but every accepted slice carries
  fresh, reproducible local evidence.
- The highest-risk application interface is challenged before schema and
  integrations depend on it.
- Both movie and episode paths stay present in every product-bearing slice.
- Phase 1 breadth remains in scope, but work cannot hide for months behind one
  end-of-phase result.
- PLAN.md and the status log must name the current slice and its exit evidence.

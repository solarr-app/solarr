# ADR-0020: run the acquisition tracer before Prowlarr sync

- Status: accepted
- Date: 2026-08-21
- Scope: Phase 1C sequencing (order of 1C.2c and 1C.3 only)
- Amends: ADR-0018 Decision 7, ADR-0017 Decision 1, PLAN.md §5 Phase 1C and §9
- Builds on: ADRs 0014, 0017–0018

## Context

ADR-0017 and ADR-0018 ordered Phase 1C as library CLI → plugin host → Prowlarr
sync (1C.2c) → minimal acquisition (1C.3). At the time, 1C.3 was specified to
search "through the synced indexer configuration", so Prowlarr sync appeared to
be a prerequisite for acquisition.

Phase 1C.2b changed that dependency picture. The qualified plugin host already
provides everything acquisition needs from the indexer side: the `Indexer`
contract, durable configured Torznab/Newznab instances, registry resolution by
contract and capability, and controlled probe/search conformance. Prowlarr sync
no longer adds indexer capability — it adds only the compatibility translation
that provisions those same instances from upstream payloads. The provisioning
boundary it was meant to qualify is exercised natively by 1C.2b.

Meanwhile the project's highest-rated risk (PLAN.md §6: "rewrite dies at 70%
parity") is not addressed by any landed slice. No end-to-end
search → decision → grab → import → rename loop exists, so the unified-model
thesis has produced no usage evidence yet. Every slice scheduled ahead of that
loop delays the kill/continue signal the phase gates exist to produce, while
the remaining architectural-rework risk (parser, media-claim seam, plugin
discovery path) is already retired. The correct lean is now toward the first
real acquisition, not toward more interop machinery.

## Decision 1: Phase 1C.3 executes before Phase 1C.2c

The slice identifiers do not change — 1C.2c and 1C.3 keep their names to avoid
renumbering churn across ADRs and status notes — but their execution order
swaps: 1C.3 (minimal Docker acquisition tracer) is the next implementation
slice; 1C.2c (Prowlarr sync tracer) follows its qualification.

1C.3's indexer input changes accordingly. Instead of searching "through the
synced indexer configuration" (ADR-0017 Decision 1), the acquisition tracer
searches through a durable, natively configured Torznab or Newznab plugin
instance provisioned by the paths qualified in 1C.2b. Acquisition resolves
that instance by contract and capabilities through the ordinary registry —
never by plugin ID, provisioning provenance, or media kind — so the later
Prowlarr-synced instances are substitutable without acquisition changes.

1C.3 otherwise keeps its ADR-0017/0018 shape: it adds the smallest useful
download-client adapter and runs one stored movie and one stored episode
through search → decision → grab → import → rename in Docker. Per ADR-0018
Decision 2, this slice is what justifies the first `DownloadClient` contract
in `solarr-plugin-api`; the contract lands with this slice and crosses the
same discovery, manifest, validation, lifecycle, and conformance paths as
`Indexer`.

ADR-0018 Decision 5's assignment stands unchanged: the 1C.3 search tracer
supplies the evidence for any later endpoint-deduplication policy.

## Decision 2: 1C.2c content and gate are unchanged, only later

The Prowlarr sync tracer keeps its full ADR-0018 specification and acceptance
gate. It remains a Phase 1 deliverable and the primary interop promise; this
ADR changes only when it runs.

Controlled Prowlarr traffic capture is passive and carries no implementation
commitment, so it may proceed at any time — including in parallel with 1C.3 —
but 1C.2c implementation begins only after 1C.3 qualification is recorded.

## Rejected alternatives

1. **Keep the Prowlarr-first ordering.** Its original justification —
   qualifying the provisioning boundary before acquisition depends on it — is
   already satisfied natively by 1C.2b. Retaining the order would trade the
   project's first end-to-end evidence for an interop convenience.
2. **Merge 1C.2c into 1C.3.** That combines an observed-contract
   characterization task with a slice that introduces a new plugin contract,
   obscuring which evidence qualifies which seam (contra ADR-0014's
   one-artifact-per-slice discipline).
3. **Demote 1C.2c to Phase 1D breadth.** Prowlarr sync stays a Phase 1 exit
   criterion (ADR-0017 context); only its position within 1C changes.
4. **Renumber the slices to restore lexical order.** Stable slice IDs are
   referenced throughout ADRs 0017–0018 and status notes; renumbering invites
   citation drift for zero information gain.

## Acceptance gates

### Phase 1C.3 acquisition gate (ordering-adjusted)

- A Docker deployment runs the Solarr host, a controlled Torznab/Newznab
  source, and one real download client (qBittorrent or SABnzbd).
- The searched indexer is a durable natively configured plugin instance; no
  Prowlarr component participates in the tracer.
- One stored movie and one stored episode each complete
  search → decision → grab → import → rename end-to-end, with the resulting
  files observable on disk under the expected names.
- The `DownloadClient` contract ships in `solarr-plugin-api`, is discovered
  through the same entry-point path as `Indexer`, and passes a kind-specific
  conformance suite; generic modules gain no concrete-adapter imports.
- Acquisition resolves indexer and download-client instances by contract and
  capabilities only; existing claim, parser-import, and owner-branch
  architecture tests stay green (no media-kind branches enter core).
- Baseline local gates (tests, basedpyright strict, ruff, lock) pass and the
  tracer evidence is recorded before 1C.2c implementation
  begins.

### Phase 1C.2c Prowlarr gate

Unchanged from ADR-0018; executes after the gate above.

# ADR-0034: free-text metadata search is a provider capability, and adds are idempotent

- Status: accepted
- Date: 2026-08-24
- Scope: `solarr-plugin-api` metadata contract, built-in TMDB/TVDB providers,
  native `/api/v1` discovery surface
- Builds on: ADR-0018 (plugin contracts), ADR-0029 (provider-neutral metadata)

## Context

Phase 3.3 needs one search box that finds both a film and a series and adds
either one. The `MetadataProvider` contract that slice 2.4 introduced could only
resolve an identifier: `lookup(MetadataLookup)`. The compatibility surfaces hid
that gap, because upstream's own `movie/lookup` and `series/lookup` are reached
with `tmdb:78`-shaped terms and the ecosystem clients already know the numbers
they want. A human adding a title does not.

Two smaller questions came with it. A search response is a summary — no episode
catalog, no release dates — so it must not be the document an add is written
from. And a browser that never sees an add's response has to be able to repeat
the request, because the alternative is a duplicate library entry or a person
guessing.

## Decision

1. `MetadataProvider` gains `search(MetadataQuery) -> tuple[MetadataCandidate, ...]`
   as a required method, and the `search` capability in a manifest is what makes
   an instance eligible. A provider that does not serve a requested kind answers
   `()`, the way `lookup` answers `None`. The contract package is pre-1.0 and
   freezes at Phase 4, so this is an additive change rather than a break.
2. `MetadataCandidate` is a distinct type from `MetadataResult`. It carries only
   what a person needs to choose — kind, identifier, title, year, overview,
   poster — and deliberately cannot be added from. The host re-resolves the
   chosen identifier through `lookup` before it writes, so a stale or
   client-edited summary can never be persisted.
3. The host asks *every* capable instance and deduplicates on the identifier an
   add would use, rather than taking the first provider's answer as `lookup`
   does. An identifier has one right answer; a term does not.
4. Search results are bounded by the host (`MAX_SEARCH_RESULTS`), and kinds that
   cannot be searched are named in the answer rather than dropped. "No series
   provider is configured" and "nothing matched" are different facts.
5. `POST /api/v1/library` is idempotent. A target's key is derived from the
   external identifiers it was resolved by, so re-adding the same identifier
   addresses the same target: the first request answers `201` with
   `created: true`, and any repeat answers `200` with `created: false` and the
   same target. Nothing partial lands either way, because the add is still one
   `LibraryWriteService` transaction.

## Consequences

- Third-party metadata plugins must implement `search`. Answering `()` for every
  kind and omitting the `search` capability is a legitimate, working provider.
- The unified add journey needs no compatibility call and no frontend-only
  backend: `GET /api/v1/metadata/search` and `POST /api/v1/library` are the whole
  surface, plus the existing root-folder and quality-profile reads.
- Discovery stays media-kind-blind. `DiscoveryService` is handed a registry of
  kinds, each carrying the owner its targets are filed under and the write that
  commits them; adding a media type is one more registry entry at the
  composition root, not a branch in core.
- The client can safely retry an add. It does, twice, which is only correct
  because of decision 5.
- Not decided here: artwork. A candidate carries the provider's own remote poster
  URL, and the add screen deliberately did not render it — the native surface
  proxied no images, so displaying one would have the browser reach a provider's
  CDN directly. **Decided since by ADR-0038**: the host fetches, caches and
  serves cover art itself, the browser only ever loads same-origin images, and
  `MetadataCandidateResponse` states `poster` as a boolean rather than handing a
  provider URL to a client.

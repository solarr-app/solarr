# ADR-0100: audiobook indexers sync through a Readarr-shaped surface

- Status: accepted; implemented
- Date: 2026-12-31
- Issue: [#149](https://github.com/solarr-app/solarr/issues/149)
- Amends: [ADR-0092](0092-audiobook-acquisition.md) ("Indexers")
- Builds on: [ADR-0018](0018-server-plugin-host-before-prowlarr-sync.md),
  [ADR-0093](0093-optional-media-kinds.md)

## Context

Prowlarr sends an application only the indexers that carry one of its sync
categories. Connected as Sonarr and Radarr, Solarr never receives an indexer that
only carries audiobooks. Prowlarr has no Solarr application.

## Decision

- **Solarr answers as Readarr under `/readarr/api/v1`**, for the indexer sync and
  the status only. Every other path is upstream's bodiless 404. There is no
  Readarr library, so the surface has no compat ids (ADR-0025) and is not one of
  `SURFACES`.
- **It is characterized from recorded traffic**, as the other two are: Prowlarr
  2.5.2 against the last Readarr build, 0.4.18.2805
  (`tests/fixtures/prowlarr_sync_readarr/`).
- **A synced indexer searches audiobooks at once.** Its categories become the
  instance's audiobook categories, and every other kind is off. This amends
  ADR-0092, whose `none` still applies to Sonarr and Radarr entries: a Readarr
  application is an explicit request for audiobooks. An indexer that arrives
  through several applications is therefore searched for audiobooks by one entry.
- **The Books family (`7000`–`7999`) is dropped**, because no media kind here is an
  e-book. An indexer left without a category is stored and searches nothing.
  Refusing it would make every sync repeat the attempt and log an error.
- **A person's audiobook categories win over a sync.** Until a person edits them they
  follow Prowlarr, so an indexer that gains `3030` there is searched. A value other
  than the previous sync's is an edit. The stored definition then records that, so the
  edit stays for good, also after a sync that states the same value.
- **Other categories pass through.** Someone who adds `3010` or `8010` to the sync
  categories has audiobooks filed there.
- **With audiobooks switched off the sync works the same**, and nothing searches
  the indexers. Prowlarr shows only a status code for a refusal, and reports a `400`
  as a wrong Prowlarr address.

## Alternatives considered

Prowlarr 3.2.1 has seven application types. Two more sync `3030` by default:

- **LazyLibrarian.** Another protocol: writes are `GET` requests with the API key in
  the URL, indexers are identified by name, and the connection test does not check
  that Solarr can reach Prowlarr.
- **Lidarr.** The same API shape as Readarr, but it syncs all music categories too,
  so every music indexer would arrive.

Adding `3030` to the Radarr application does not work: that surface's `categories`
are movie categories.

## Consequences

- Readarr is retired. If Prowlarr removes the application, synced indexers stay and
  new ones need another way in; Lidarr's would be the smallest change.
- An audiobook category a person set earlier on a Sonarr or Radarr entry stays, so
  that indexer is asked twice until they set it back to `none`.

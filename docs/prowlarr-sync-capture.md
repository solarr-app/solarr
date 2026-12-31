# Prowlarr application sync — observed traffic

> Background record, accurate when written and not kept up to date. Current guides
> are in the [documentation index](README.md).

Characterization for Phase 1C.2c. Everything here was recorded from a real
Prowlarr syncing to a real Sonarr and a real Radarr; nothing is inferred from
upstream source reading. The fixtures live in `tests/fixtures/prowlarr_sync/`
and the harness that produced them in `docker/capture/`.

ADR-0020 Decision 2 makes this capture passive: it carries no implementation
commitment and only fixes the contract the later compatibility adapters must
answer.

## Captured against

| Component | Version |
|---|---|
| Prowlarr | 2.5.2.5491 (`lscr.io/linuxserver/prowlarr`, digest pinned in `docker/capture/compose.yaml`) |
| Sonarr | 4.0.19.2979 |
| Radarr | 6.3.0.10514 |

`tests/fixtures/prowlarr_sync/manifest.json` records the same versions next to
a per-scenario operation index, so a re-capture against newer upstreams is a
diff rather than a re-read.

## How the capture works

`docker/capture/run-capture.sh` starts a five-service stack from empty state:
Prowlarr, real Sonarr, real Radarr, a recording reverse proxy, and two
controlled indexer sources (the Phase 1C.3 Torznab fixture plus a small usenet
fixture, because a real Prowlarr refuses to save a usenet indexer whose feed
advertises torrent enclosures). Prowlarr's application entries point at the
proxy, so every Sonarr/Radarr request is recorded before it reaches the real
application and the response is recorded on the way back.

`docker/capture/capture.py` drives only Prowlarr's own API — Prowlarr generates
all downstream traffic itself. Config files are preseeded so API keys are
known in advance (`docker/capture/arr_conf.py`).

Two deliberate capture artifacts:

- the forwarded request's `Accept-Encoding` is rewritten to `identity`, because
  upstream answers Brotli and the stdlib cannot expand it. Recorded request
  headers are the ones actually received, and each record notes the rewrite.
- credential values are replaced with `<redacted>` in headers, query strings,
  and JSON credential fields. Field names, types, and ordering survive.

## Observed operations

Only five remote endpoints are used, all under the versioned compatibility
path. Prowlarr never touches any other Sonarr/Radarr surface.

| Operation | Method and path | Observed responses |
|---|---|---|
| Read remote indexer schema | `GET /api/v3/indexer/schema` | `200` with the full implementation list |
| Test a candidate indexer | `POST /api/v3/indexer/test` | `200` with body `{}` |
| List remote indexers | `GET /api/v3/indexer` | `200` with an array (empty array before the first sync) |
| Read one remote indexer | `GET /api/v3/indexer/{id}` | `200` |
| Create | `POST /api/v3/indexer` | `201` plus a `Location` header naming the new resource |
| Update | `PUT /api/v3/indexer/{id}` | `202` plus `Location`; `400` on validation failure |
| Delete | `DELETE /api/v3/indexer/{id}` | `200` with body `{}` |

Authentication is the `X-Api-Key` header on every request. Responses carry
`X-Application-Version`, `Server: Kestrel`, and `Cache-Control: no-cache,
no-store`.

## Scenarios

| Fixture | What it records |
|---|---|
| `applications_test.json` | Prowlarr testing an unsaved application: read the remote schema, then `POST /api/v3/indexer/test`. Nothing persists. |
| `sync_create.json` | Application saved with `fullSync`: test, list, then one create per Prowlarr indexer on each surface. |
| `sync_resync_noop.json` | A full resync when both indexers already exist remotely: list, then read each by id. No write. |
| `sync_update.json` | A Prowlarr-side rename plus priority change: list, read, then `PUT`. |
| `sync_delete.json` | Removing the Prowlarr indexer: `DELETE` on both surfaces, then a list/read reconciliation pass. |
| `force_save_retry.json` | The application rejects the save (`400`, unreachable Prowlarr URL), and Prowlarr immediately repeats the same request with `?forceSave=true`, which answers `202`. |

## Payload shape

One Prowlarr indexer becomes one remote indexer per application. The wrapper is
identical on both surfaces:

```json
{
  "id": 0,
  "enableRss": true,
  "enableAutomaticSearch": true,
  "enableInteractiveSearch": true,
  "priority": 25,
  "name": "capture-torznab (Prowlarr)",
  "implementation": "Torznab",
  "configContract": "TorznabSettings",
  "tags": [],
  "fields": [{"name": "baseUrl", "value": "http://prowlarr:9696/1/", "type": "textbox", "advanced": false}]
}
```

Stable facts across the capture:

- `implementation` is `Torznab` for torrent indexers and `Newznab` for usenet
  ones, with `configContract` the matching `…Settings` literal. Nothing else
  appears; Prowlarr never syncs its own indexer definition names.
- `name` is the Prowlarr indexer name with a literal `" (Prowlarr)"` suffix.
  The test payload is named `Test (Prowlarr)`.
- `baseUrl` points back at Prowlarr as `{prowlarrUrl}/{prowlarrIndexerId}/`,
  with a trailing slash, and `apiPath` is `/api`. The `apiKey` field carries
  Prowlarr's own API key — the remote indexer talks to Prowlarr, not to the
  upstream tracker.
- `categories` is media-type specific and set by the syncing application:
  `[5000]` (TV) for Sonarr, `[2000]` (Movies) for Radarr. The two surfaces are
  independent resources with independent remote ids. Solarr configures each
  instance's search kinds from them: Sonarr's `categories` and
  `animeCategories` for series and anime, Radarr's `categories` for movies,
  an empty list as `none` (upstream makes no request for it), and `none` for
  the kinds the other application searches, which its own resource serves.
  Prowlarr must therefore list Solarr as both a Sonarr and a Radarr
  application: synced to one surface only, indexers never serve the other
  application's searches, as a Sonarr-only sync would never search movies.
- The remaining fields are the target application's own settings contract, not
  Prowlarr's: Sonarr adds `animeCategories`, `animeStandardFormatSearch`;
  Radarr adds `multiLanguages`, `removeYear`, `requiredFlags`; both add
  `minimumSeeders` and the `seedCriteria.*` group for Torznab. Fields with no
  value are sent with `name`/`type`/`advanced` and no `value` key at all.
- `id` is `0` on create; on update Prowlarr sends the remote id in both the
  path and the body.

## Error and retry semantics

- Validation failures answer `400` with an array of
  `{propertyName, errorMessage, severity, isWarning}` objects. Connectivity
  failures use an empty `propertyName`; uniqueness failures name the property
  and add `errorCode`, `attemptedValue`, and
  `formattedMessagePlaceholderValues`.
- On a `400`, Prowlarr retries the identical request once with
  `?forceSave=true`. Upstream then persists without re-validating and answers
  `202`. This is the only query parameter observed anywhere in the capture.
- A duplicate create answers `400` with `errorCode: "PredicateValidator"` on
  `Name`, and a raced duplicate can surface as `409` with a database-constraint
  message — observed while two syncs overlapped, and the reason the canonical
  fixtures serialize their scenarios. Upstream source (`ProviderControllerBase`)
  states the rule as a case-insensitive "Should be unique" in the shared
  validator, which `forceSave` does not skip; the retry skips only the
  connection test (ADR-0018 Decision 5).
- Deletes are idempotent in practice: the same `DELETE` was issued twice
  (indexer-removed event plus the explicit sync command) and answered `200`
  both times.

## What implements this

Phase 1C.2c landed against this capture: `src/solarr/compat/` (schema asset,
renderer, and Starlette routes) over `src/solarr/provisioning.py`, with
`tests/test_prowlarr_sync.py` replaying every scenario below. The slice has two
deliberate divergences.

## Notes for the implementation slice

- ADR-0018's gate list expected a schema fetch, and one exists — but it is part
  of the *application test* path, not the sync path. Sync itself never reads
  the schema: Prowlarr builds each payload from its own per-application
  mapping. A compatibility surface therefore needs `GET /api/v3/indexer/schema`
  to answer plausibly for the test flow while sync correctness depends only on
  the five write/read operations above.
- The observed contract is narrow enough to implement literally: seven
  operations, one query parameter, two implementation literals, and one field
  list per implementation per surface.
- Remote ids are assigned by us and are the only correlation Prowlarr keeps.
  Nothing in the traffic ties the Sonarr resource to the Radarr resource, which
  matches ADR-0018 Decision 5's refusal to merge them by name.

## Readarr

Recorded on 2026-12-31 for [ADR-0100](adr/0100-readarr-indexer-sync.md) with the same
harness, `docker/capture/run-capture.sh readarr`: Prowlarr 2.5.2.5491 against Readarr
0.4.18.2805, its last build. The fixtures are in `tests/fixtures/prowlarr_sync_readarr/`.
The operations, headers, status codes and forced retry are those above, except:

- Every path is under `/api/v1`.
- `categories` holds what the indexer supports of the application's sync categories,
  by default `3030` and `7000`-`7060`. A parent is stated beside its child: an indexer
  with `3030` and `7020` arrives as `[7000, 3030, 7020]`.
- Torznab has one more field, `seedCriteria.discographySeedTime`.
- Prowlarr does not call `/system/status`. Its answer was read from the same build.

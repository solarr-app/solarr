# Phase 2 scoping capture — Overseerr, Bazarr, Recyclarr, Notifiarr

> Background record, accurate when written and not kept up to date. Current guides
> are in the [documentation index](README.md).

Characterization for Phase 2 (PLAN §5, slice 2.0). Everything here was recorded
from stock ecosystem tools talking to a real Sonarr and a real Radarr; nothing is
inferred from upstream source reading. The fixtures live in
`tests/fixtures/compat_scope/` and the harness that produced them in
`docker/compat-capture/`.

Like the Prowlarr capture before it (`docs/prowlarr-sync-capture.md`), this
capture is passive: it carries no implementation commitment and only fixes the
contract the later compatibility transports must answer.

## Captured against

| Component | Version |
|---|---|
| Sonarr | 4.0.19.2979 (`lscr.io/linuxserver/sonarr`, digest pinned in `docker/compat-capture/compose.yaml`) |
| Radarr | 6.3.0.10514 |
| Overseerr | 1.35.0 (`sctx/overseerr`) |
| Bazarr | 1.6.0 (`lscr.io/linuxserver/bazarr`) |
| Recyclarr | v7.5.2 (`ghcr.io/recyclarr/recyclarr`) |
| Notifiarr | `golift/notifiarr` (digest pinned; see the blocker below) |

`tests/fixtures/compat_scope/manifest.json` records the same versions next to a
per-scenario operation index and the run's blockers, so a re-capture against
newer upstreams is a diff rather than a re-read. The pinned upstream OpenAPI
specs sit in `tests/fixtures/compat_scope/openapi/` with their provenance;
`tools/pin_upstream_openapi.py` refreshes them and
`tests/test_compat_scope.py` asserts every captured operation appears in them.

## How the capture works

`docker/compat-capture/run-capture.sh` starts a stack from empty state: real
Sonarr, real Radarr, the recording reverse proxy from `docker/capture/`, and
stock Overseerr, Bazarr, and Notifiarr; Recyclarr runs as a one-shot. Every tool
is configured to reach Sonarr and Radarr through the recorder, so all of their
traffic is observed. `docker/compat-capture/drive.py` then drives each tool
through its own API or CLI — it never issues an *arr request itself — and slices
the recorder's journal into one fixture per scenario.

Only the tool under capture stays running: Bazarr holds a SignalR connection open
and polls the queue, which would otherwise leak into every other tool's fixture.
The library the tools read (one series, one movie) is seeded straight against
Sonarr and Radarr on their published ports, so setup traffic never reaches the
journal.

The recorder gained WebSocket support for this capture: a request carrying
`Upgrade: websocket` is tunneled, the handshake forwarded byte-for-byte, and
every frame relayed verbatim and journaled with its direction, opcode, and
payload. It also accepts `RECORDER_BLOCKED`, a list of path prefixes answered
`404` instead of forwarded, which is how the degradation experiment below runs.

### Two documented deviations

Neither tool is patched, but two things had to be arranged:

- **Overseerr's setup wizard only admits a Plex or Jellyfin account.** An
  unattended capture cannot complete it, so
  `docker/compat-capture/seed_overseerr_admin.py` writes the one administrator
  row into Overseerr's own schema while Overseerr is stopped — the same row the
  wizard would create. Overseerr's API-key path resolves the administrator from
  that table; nothing else is touched.
- **Notifiarr's client is inert without a notifiarr.com account API key.** The
  capture runs it with a placeholder, which is why it appears as a blocker rather
  than a scenario.

## Per-tool endpoint matrix

Generated from the fixtures by `tools/render_compat_matrix.py`; a test fails if
this table and the capture disagree. "Needed by workflow" names the captured
workflows in which the tool issued the request, which is the evidence for what a
given workflow actually requires.

<!-- BEGIN endpoint-matrix -->
| Tool | Method | Path | Surfaces | Observed status | Needed by workflow |
|---|---|---|---|---|---|
| Bazarr | GET | `/api/system/status` | radarr+sonarr | 404 | signalr |
| Bazarr | GET | `/api/v3/episode` | sonarr | 200 | connect, library_sync, signalr |
| Bazarr | GET | `/api/v3/movie` | radarr | 200 | connect, library_sync, signalr |
| Bazarr | GET | `/api/v3/qualityprofile` | radarr | 200 | connect, library_sync, signalr |
| Bazarr | GET | `/api/v3/rootfolder` | radarr+sonarr | 200 | connect, library_sync, signalr |
| Bazarr | GET | `/api/v3/series/` | sonarr | 200 | connect, library_sync, signalr |
| Bazarr | GET | `/api/v3/system/status` | radarr+sonarr | 200 | signalr |
| Bazarr | GET | `/api/v3/tag` | radarr+sonarr | 200 | connect, library_sync, signalr |
| Bazarr | GET | `/signalr/messages` | radarr+sonarr | 101 | signalr |
| Bazarr | POST | `/signalr/messages/negotiate` | radarr+sonarr | 200 | signalr |
| Bazarr | WS | `/signalr/messages` | radarr+sonarr | 101 | connect, library_sync, signalr |
| Overseerr | GET | `/api/v3/languageprofile` | sonarr | 200 | connect |
| Overseerr | GET | `/api/v3/movie` | radarr | 200 | library |
| Overseerr | GET | `/api/v3/movie/lookup` | radarr | 200 | request |
| Overseerr | GET | `/api/v3/qualityProfile` | radarr+sonarr | 200 | connect |
| Overseerr | GET | `/api/v3/rootfolder` | radarr+sonarr | 200 | connect |
| Overseerr | GET | `/api/v3/series` | sonarr | 200 | library |
| Overseerr | GET | `/api/v3/system/status` | radarr+sonarr | 200 | connect |
| Overseerr | GET | `/api/v3/tag` | radarr+sonarr | 200 | connect |
| Overseerr | POST | `/api/v3/movie` | radarr | 201 | request |
| Recyclarr | GET | `/api/v3/customformat` | radarr+sonarr | 200 | sync |
| Recyclarr | GET | `/api/v3/qualitydefinition` | radarr+sonarr | 200 | sync |
| Recyclarr | GET | `/api/v3/qualityprofile` | sonarr | 200 | sync |
| Recyclarr | GET | `/api/v3/qualityprofile/schema` | sonarr | 200 | sync |
| Recyclarr | GET | `/api/v3/system/status` | radarr+sonarr | 200 | sync |
| Recyclarr | POST | `/api/v3/customformat` | sonarr | 201 | sync |
| Recyclarr | PUT | `/api/v3/qualitydefinition/update` | radarr+sonarr | 202 | sync |
| Recyclarr | PUT | `/api/v3/qualityprofile/1` | sonarr | 202 | sync |
<!-- END endpoint-matrix -->

## Authentication is not one mechanism

The Prowlarr capture showed only `X-Api-Key`. This capture contradicts the
assumption that the header is enough:

| Tool | How it authenticates |
|---|---|
| Overseerr | `?apikey=` query parameter on every request |
| Bazarr | `?apikey=` query parameter on every REST request |
| Bazarr (SignalR) | `?access_token=` query parameter on negotiate and on the WebSocket upgrade |
| Recyclarr | `X-Api-Key` request header |

A compat kernel that only reads the header would fail Overseerr's and Bazarr's
connection tests outright.

No tool ever presents a wrong credential, so the `authentication` scenario is
the one thing in this capture the driver asks for itself: the same
`system/status` read with no key, a wrong header, a wrong query parameter, and
then each valid form. Both surfaces answer a rejected key with **`401`, an empty
body, and a single `Server: Kestrel` header** — no cache directives and no
version header, because the request never reaches a controller. Every valid form
answers `200`.

## Routing quirks the transports must match

- **Case-insensitive paths.** Overseerr requests `/api/v3/qualityProfile`;
  Recyclarr and Bazarr request `/api/v3/qualityprofile`. ASP.NET routes
  case-insensitively and both work upstream.
- **A trailing slash is equivalent.** Bazarr requests `/api/v3/series/` (the
  collection, with a trailing slash) and Sonarr answers the list.
- **Non-RESTful write paths.** Recyclarr updates quality definitions with
  `PUT /api/v3/qualitydefinition/update` and gets `202 Accepted`; profile updates
  are `PUT /api/v3/qualityprofile/{id}`, also `202`. Creates answer `201`.
- **A probe that must 404.** Bazarr asks `GET /api/system/status` before
  `GET /api/v3/system/status`; upstream answers `404` for the first, and the
  pinned specs agree it does not exist. Answering it would change Bazarr's
  version detection.

## Shared response facts

Every 200 answer from both surfaces carried:

```text
Content-Type: application/json; charset=utf-8
Cache-Control: no-cache, no-store
Expires: -1
Pragma: no-cache
Vary: Accept-Encoding
Server: Kestrel
X-Application-Version: <the emulated upstream version>
```

These are the same headers `src/solarr/compat/indexers.py` already renders for
the Prowlarr surface, which is why the kernel extraction in slice 2.2 is an
extraction and not a new design.

## SignalR

Bazarr's live feed is real traffic that **no upstream OpenAPI spec describes**;
the shapes here are the only contract. One session, per surface:

1. `POST /signalr/messages/negotiate?access_token=<apikey>` → `200` with
   `{"negotiateVersion": 0, "connectionId": "...", "availableTransports":
   [{"transport": "WebSockets", "transferFormats": ["Text", "Binary"]},
   {"transport": "ServerSentEvents", ...}, {"transport": "LongPolling", ...}]}`
2. `GET /signalr/messages?access_token=<apikey>&id=<connectionId>` upgrades to a
   WebSocket (`101`)
3. Client sends the handshake `{"protocol": "json", "version": 1}` terminated by
   the record separator `\x1e`; the server answers `{}\x1e`
4. The server then pushes `{"type": 1, "target": "receiveMessage", "arguments":
   [{"name": "<event>", "body": {...}}]}` frames — the first is always
   `{"name": "version", "body": {"version": "<upstream version>"}}`, followed by
   resource events such as `health` and `queue`
5. The client sends `{"type": 6}` keepalive pings for the life of the connection

### Degradation experiment and decision

With the recorder answering every `/signalr` path `404`, Bazarr was restarted and
put through the same workflow. Result: Bazarr still detected both upstream
versions, still enumerated the library, and still ran both sync tasks — it lost
only the live push. The `signalr_blocked` fixture is that run, and
`tests/test_compat_scope.py` pins the finding.

**Decision: SignalR is best-effort for Phase 2, not exit-gating.** Bazarr
functions without it; what it loses is immediacy — it falls back to its scheduled
sync instead of reacting to an import event. Slice 2.6 still implements the
minimal endpoint, because "subtitles appear right after an import" is the
behaviour users notice, but Phase 2 exit does not hang on it.

## Metadata lookup

Overseerr does its own TMDB work: nothing in the capture asks Sonarr or Radarr
for discovery metadata. Its library read is exactly two calls — `GET
/api/v3/series` and `GET /api/v3/movie`, each returning the whole library — which
a stored-library projection answers.

The add path is different. `POST /api/v3/movie` is preceded by
`GET /api/v3/movie/lookup?term=tmdb:<id>`: Overseerr resolves the title through
**Radarr's** lookup before asking Radarr to add it.

**Finding: a `MetadataProvider` is required, but narrowly.** Slice 2.3's library
projection needs no live metadata. The lookup endpoint that slice 2.4's add flow
depends on does, and only for resolving an id (`tmdb:<id>`, `tvdb:<id>`) into an
addable resource. That is the first `MetadataProvider` exercise, and it is scoped
to id resolution rather than to search.

## Recyclarr and Notifiarr — exit promotion

- **Recyclarr: promoted to exit-gating.** Its full sync run needs no surface
  beyond what slices 2.2 and 2.5 already owe: `system/status`, `customformat`
  (read and create), `qualitydefinition` (read and the `/update` write),
  `qualityprofile` (read, `schema`, and the id write). It authenticates with the
  header the kernel already handles. There is no reason to leave it best-effort.
- **Notifiarr: stays best-effort, blocked.** Its client only reaches an *arr when
  notifiarr.com instructs it to, which needs a real account key; with a
  placeholder it logs its configuration and issues no request. This capture
  therefore has no evidence of what Notifiarr requires, and the Phase 2 exit
  gate cannot honestly depend on it. What slice 2.6 can verify is the outbound
  half — that Solarr's webhook payloads match the Sonarr/Radarr schemas
  Notifiarr consumes — which is a fixture comparison, not a live integration.
  Revisit if a maintainer account becomes available.

## What this means for the Phase 2 slices

| Slice | What the capture obliges |
|---|---|
| 2.1 | Replay these fixtures against Solarr; the tolerated-delta list starts empty |
| 2.2 | Kernel accepts `X-Api-Key`, `?apikey=`, and `?access_token=`; case-insensitive routing; trailing-slash tolerance; the shared header set; `system/status`, `tag`, `languageprofile` reads. `health` is in that set from the *arr contract rather than from this capture — no tool here asked for it. `rootfolder` and `qualitydefinition` are mounted here but answered empty: they have no native record to project, so their content is owed to 2.3 and 2.5 (corrected by ADR-0026) |
| 2.3 | `GET /api/v3/series`, `GET /api/v3/episode`, `GET /api/v3/movie` as whole-library projections, and `GET /api/v3/rootfolder` with real content |
| 2.4 | `GET /api/v3/movie/lookup` (id resolution), `POST /api/v3/movie` answering `201` |
| 2.5 | `customformat` read and create, `qualitydefinition` read and `PUT .../update` answering `202`, `qualityprofile` read, `schema`, and `PUT .../{id}` answering `202` |
| 2.6 | The SignalR sequence above, best-effort per the decision; webhook payloads for Notifiarr |
| 2.7 | Overseerr and Bazarr through the same Docker loop with zero patches; Recyclarr as an exit gate |

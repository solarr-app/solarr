# Connect other applications

Solarr answers as Sonarr under `/sonarr` and as Radarr under `/radarr`. An
application that talks to them can use Solarr instead, configured twice:

| Setting | As Sonarr | As Radarr |
| --- | --- | --- |
| Address | `http://solarr:8989/sonarr` | `http://solarr:8989/radarr` |
| API key | Solarr's, from Settings → General | The same key |

`solarr:8989` is the address from another container on the same Compose network. From
elsewhere, use the published one, such as `http://192.168.1.10:3018/sonarr`, which
needs [`SOLARR_BIND`](installation.md#compose-settings) set. If the application has
separate fields, the path goes in **URL Base**.

## What has been checked

| Application | State |
| --- | --- |
| Prowlarr | Indexer sync works |
| Overseerr | Connection tests, library scan and requests work |
| Bazarr | Library sync, live updates and subtitles work |
| Recyclarr | Full sync of custom formats, scores and quality sizes works |
| Notifiarr | Not tested with a real account |

Each works unmodified, in an automated run against the real application
([Overseerr, Bazarr and Recyclarr](../docker/compat-verify), [Prowlarr](prowlarr-sync-capture.md)).
Others, Seerr and Maintainerr among them, may call something Solarr does not serve yet;
please [report](https://github.com/solarr-app/solarr/issues) which request failed.

Solarr reports itself as a fixed Sonarr 4 or Radarr 6 version, because applications
check it. That is unrelated to Solarr's own version.

## Prowlarr

Under Settings → Apps, add a **Sonarr** and a **Radarr** application with the addresses
above. *Prowlarr Server* must be an address Solarr can reach, since Solarr searches
through it. After **Sync App Indexers** the indexers appear under Settings → Indexers.
Change them in Prowlarr, or the next sync undoes the edit. The timeout, tags and
audiobook categories are the exceptions: set those in Solarr, and a sync keeps them.
Prowlarr's own *Query Timeout* is how long it waits for the tracker, and is not synced.

### Audiobooks

A synced indexer is not searched for audiobooks until you say so. With
[audiobooks switched on](setup.md#audiobooks), edit the indexer under Settings → Indexers,
change **Audiobook categories** from `none` to the numbers it files audiobooks under,
usually `3030`, and save. Later syncs keep your choice. Where an indexer is listed twice,
set it on one of the two.

## Overseerr

Add Solarr under Settings → Services, once as a Radarr server and once as a Sonarr
server. Quality profiles and root folders come from Solarr, so
[set those up](setup.md#configure-solarr) first.

## Bazarr

Enable Sonarr and Radarr in Bazarr's settings with the addresses above. Bazarr must see
media files at the same paths as Solarr.

## Recyclarr

Give the `sonarr` and `radarr` instances in `recyclarr.yml` the addresses above. The two
share one Solarr, but each sees only the custom formats for its own kind of title.

## Your own scripts

Use the native API at `/api/v1` with the key in an `X-Api-Key` header; signed in,
`/openapi.json` describes it. There is a generated
[Python client](../packages/sdk-python/README.md), and the
[command line](cli.md) covers the same operations. A **Webhook** under Settings →
Connect announces imports and upgrades, not grabs. Its payload format is the one
Sonarr uses (series), the one Radarr uses (movies), or Solarr's own, which is the
same for every kind:

```json
{"eventType": "import", "kind": "movie", "title": "…", "authors": [],
 "narrators": [], "year": 1999, "path": "…", "files": ["…"], "quality": "…",
 "release": "…", "indexer": "…", "downloadClient": "…", "isUpgrade": false}
```

`path` is the title's folder. `year` is `null` when unknown.

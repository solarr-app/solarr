# Install and write plugins

A plugin is an ordinary Python package that connects Solarr to one kind of service. The
built-in integrations use the same contract, so `src/solarr/builtins/` has a full
example of most kinds.

## Install a plugin

`solarr plugin add` installs a plugin, with its own dependencies, into a folder of its
own under `SOLARR_PLUGINS_DIR`. The image sets it to `/data/plugins`, on the data
volume, so plugins outlive the image. Solarr loads them when it starts:

```bash
docker compose exec solarr solarr plugin add https://github.com/ORG/REPO
docker compose restart solarr
```

Without `@REF` it installs the newest release tag; `https://github.com/ORG/REPO@v1.2.0`
picks a tag, branch or commit. It says which version and commit it found and asks before
it builds anything; `--yes` answers for it. The plugin's dependencies must be ready-made
wheels from the package index uv uses
([a private index](installation.md#a-private-package-index)).

A plugin from a folder works the same way, with an absolute path. In Docker the folder
must be visible inside the container, so mount it in `docker-compose.override.yml`
first:

```yaml
services:
  solarr:
    volumes:
      - ./my-plugins:/data/dev:ro
```

```bash
docker compose exec solarr solarr plugin add /data/dev/solarr-notify-file
```

`plugin installed` lists what was added this way, with any problem.
`plugin update NAME` moves one to its newest release, and `plugin update` every one; it
refuses an update that would stop saved connections working, and keeps the version it
replaces. `plugin rollback NAME` returns to that version and the settings kept from before
the update. `plugin remove NAME` forgets one. Its saved connections are kept and work again
if it is added again. Restart Solarr after each change; [the CLI guide](cli.md#managed-plugins)
has every option. Outside Docker, set `SOLARR_PLUGINS_DIR` for both the server and these
commands ([install](installation.md#without-docker)).

A plugin that does not load never stops Solarr starting. The *Plugins* health check on
the System page names it, and its connections show as unavailable with their settings
kept. If a plugin's folder has gone, the next start rebuilds it at its recorded version
when it can; otherwise the health check names the command to run.
Before upgrading Solarr, `solarr plugin check` from the new version says whether it
will load every plugin ([upgrade](installation.md#upgrade)).

A plugin runs in its own process, so a crash does not take Solarr down. That is not a
sandbox: a plugin can do whatever Solarr's user can. Install only code you trust.

## Write a plugin

| Kind | Definition class | Entry-point group | Built in |
| --- | --- | --- | --- |
| Indexer | `IndexerDefinition` | `solarr.indexers` | Newznab, Torznab |
| Download client | `DownloadClientDefinition` | `solarr.download_clients` | qBittorrent, SABnzbd |
| Metadata provider | `MetadataProviderDefinition` | `solarr.metadata_providers` | TMDB, TheTVDB, TVmaze |
| Notifier | `NotifierDefinition` | `solarr.notifiers` | Webhook |
| Media server | `MediaServerDefinition` | `solarr.media_servers` | Jellyfin, Audiobookshelf |

A media server that can look again at changed folders names `library-update` and the
kinds it holds (`movie`, `series`, `audiobook`) in its capabilities, and implements
`LibraryUpdatingMediaServer`.

The contract is the `solarr-plugin-api` package
([source](../packages/plugin-api/src/solarr_plugin_api)). It has no dependencies, and each
protocol's docstring states what the host expects.

A manifest names the contract version it was written for; today that is 1.
Solarr loads plugins for its current version and the one before it. A plugin
on the older one still works, and the Plugins health check names it so it can
be updated before the release after next stops loading it.

### A complete notifier

This one appends a line to a file for every event.

`pyproject.toml`:

```toml
[project]
name = "solarr-notify-file"
version = "0.1.0"
requires-python = ">=3.12"
dependencies = [
    "solarr-plugin-api @ git+https://github.com/solarr-app/solarr#subdirectory=packages/plugin-api",
]

[project.entry-points."solarr.notifiers"]
file = "solarr_notify_file:definition"

[build-system]
requires = ["hatchling"]
build-backend = "hatchling.build"

[tool.hatch.metadata]
allow-direct-references = true
```

`src/solarr_notify_file/__init__.py`:

```python
from collections.abc import Mapping
from pathlib import Path

from solarr_plugin_api import (
    NOTIFIER_KIND,
    ConfigField,
    NotificationEvent,
    NotifierDefinition,
    PluginManifest,
    ProbeResult,
)


class FileNotifier:
    def __init__(self, configuration: Mapping[str, str]) -> None:
        self._path = Path(configuration["path"])
        if not self._path.is_absolute():
            raise ValueError("the path must be absolute")

    def probe(self) -> ProbeResult:
        if self._path.parent.is_dir():
            return ProbeResult(True, "the folder exists")
        return ProbeResult(False, f"{self._path.parent} is not a folder")

    def notify(self, event: NotificationEvent) -> None:
        with self._path.open("a", encoding="utf-8") as file:
            file.write(f"{event.occurred_at.isoformat()} {event.event_type}\n")


definition = NotifierDefinition(
    PluginManifest(
        "com.example.notify-file",  # a stable id; stored configuration refers to it
        1,  # the contract version this was written for
        "0.1.0",  # the plugin's own version
        1,  # the version of its configuration fields
        frozenset({"probe"}),
        (ConfigField("path", label="File", example="/data/events.log"),),
        kind=NOTIFIER_KIND,
        display_name="File",
    ),
    FileNotifier,
)
```

### Rules

- **Building the adapter** reads settings and does no network work. Raise `ValueError`
  to refuse one: the person configuring it sees the message.
- **`probe`** is what **Test** runs. Report a failure in the result, with what to do.
- **Secrets:** mark a credential `secret=True`, and name the address it is sent to in
  `destination_fields`. Solarr then hides it, and asks for it again when that address
  changes.
- **Time limits:** Solarr gives up on a call that takes too long, so set timeouts on your
  own requests. An indexer's search or feed read has 30 seconds and any **Test** 15. If the
  timeout is a setting, in seconds, mark its field `answer_timeout=True`: a longer value
  then raises those limits for that connection, up to 90 seconds.
- **A download client that fetches the release itself** raises `ReleaseFetchError` from
  `add` when that fails: a dead link, or a file that is no torrent or NZB. Solarr then
  blames the release and tries the next acceptable one. Any other error counts against the
  client. Leave the download link out of the message, and stop the fetch before
  `deadline_remaining()` runs out, for example with `call_deadline`: a call that times out
  counts against the client.
- The definition and the adapter's factory must be importable at module level.

### Indexers and media kinds

The host names what it searches for in `IndexerQuery.kind` and
`FeedRequest.kind`; the `SEARCH_KIND_*` constants list the values. An indexer
that a person can keep away from a kind implements `KindScopedIndexer`:

```python
    def searches(self, kind: str) -> bool:
        return kind != SEARCH_KIND_AUDIOBOOK or bool(self._audiobook_categories)
```

The host may still call an adapter for a kind it declines, so the adapter must
then return nothing and send no request. One without the method is asked for every
kind. `searches` must do no IO.

A setting that serves one media kind only says so with `ConfigField.media_kind`,
the kind's id from `/api/v1/media-kinds`. The web app leaves the field out while
that kind is switched off:

```python
ConfigField("audiobook_categories", False, label="Audiobook categories", media_kind="audiobook")
```
A `Release` may also carry what the indexer states apart from the name: `author`,
`book_title` and `languages`. Solarr matches audiobooks by them, so pass them on only
as the indexer gives them, never read from the name.

### Metadata providers: feeds and other sources' ids

Two optional methods serve the Requests pages. The host calls one only when the
manifest's capabilities name it for that kind:

| Capability | Method |
| --- | --- |
| `browse:movie`, `browse:series`, `browse:audiobook` | `browse` (`DiscoveryMetadataProvider`) |
| `bridge:series` (or `bridge:movie`, `bridge:audiobook`) | `bridge_identifier` (`IdentifierBridgeProvider`) |
| `explore:movie`, `explore:series`, `explore:audiobook` | `explore_title` (`TitleExploreProvider`) |
| `recommendations:movie`, `recommendations:series`, `recommendations:audiobook` | Ranks that provider before plain `explore:<kind>` providers |
| `person:<namespace>` | `lookup_person` (`PersonMetadataProvider`) |

```python
    def browse(self, request: MetadataDiscoveryQuery) -> MetadataDiscoveryPage:
        rows, pages = self._feed(request.kind, request.feed, request.page)
        candidates = tuple(self._candidate(row) for row in rows[: request.limit])
        return MetadataDiscoveryPage(candidates, has_more=request.page < pages)
```

- **`browse`** answers one page of a feed: `trending`, `popular`, `upcoming` or
  `top_rated`. Return an empty page for a feed you do not have. Raise when the service
  fails, so the page can say so. A candidate may carry a `rating` from 0 to 10 and a
  `backdrop_url`, a wide picture under the same rules as a poster: `https`, JPEG, PNG or
  WebP, at most 5 MiB.
- **`bridge_identifier`** is for a provider that lists titles it cannot fully describe.
  TMDB lists series, but their episodes come from another source. It is asked about an id
  no enabled source looks up, and answers the ids other sources know the title by, or
  `None` for an unknown title. Solarr reads the title by the first of those ids that
  an enabled source knows, and takes only a missing `fanart` image or `trailer_id` from
  your answer. Without a match it shows your answer, and the title cannot be requested.
- A `trailer_id`, here or in a lookup, is a YouTube video id of 11 characters. Anything
  else is dropped.
- `browse:series` and `bridge:series` do not make a provider a source of series. Only the
  plain capability, `series`, does.

### Notifiers and media kinds

A notification is an `ImportNotificationPayload`, and its subject's `kind` says
what was imported. Every notifier is sent `movie` and `series` imports. It is
sent another kind only when its manifest capabilities name it:

```python
frozenset({"probe", "notify", "movie", "series", "audiobook"})
```

Name `movie` and `series` too: the web app does not offer a plugin whose
capabilities name only media kinds that are switched off.

An audiobook subject has a `key` and no numeric `id` (it is 0); its `year` is 0
when unknown, and it has `authors` and `narrators` and no `items`. `file.files`
lists every placed file. For a book of several files, `file.path` is the book's
folder and `file.size` their total.

### Media servers and media kinds

A media server's manifest capabilities name the media kinds its history covers, and
Cleanup judges only titles of those kinds: `movie`, `series` or `audiobook`.

```python
frozenset({"probe", "activity", "audiobook"})
```

One that names none is reviewed for films and series. As with notifiers, the web app does
not offer a plugin whose capabilities name only media kinds that are switched off.

An `ActivityTarget` of kind `audiobook` is one book. Identify it by its ASIN, in the
`asin` namespace. Give it one `ActivityItem` with an empty locator, as for a film. Leave
`watched` as `None` when you cannot tell for certain whether the book was listened to.

### Change your settings

Solarr stores each connection's settings with the manifest's configuration version (the
fourth argument). When a new release renames, splits or drops a field, raise that version
and give the definition an `upgrade_configuration` function. At start Solarr calls it for
each connection saved under an older version, enabled or not, with that version and the
saved settings, secrets included. It stores what the function returns once it fits the
new fields, and keeps the old settings so a rollback can restore them.

Version 2 of the notifier above calls its `path` field `file`:

```python
def upgrade_configuration(from_version: int, configuration: Mapping[str, str]) -> Mapping[str, str]:
    converted = dict(configuration)
    if from_version < 2:
        converted["file"] = converted.pop("path")
    return converted


definition = NotifierDefinition(
    PluginManifest(
        "com.example.notify-file",
        1,
        "0.2.0",
        2,  # was 1: the fields changed
        frozenset({"probe"}),
        (ConfigField("file", label="File", example="/data/events.log"),),
        kind=NOTIFIER_KIND,
        display_name="File",
    ),
    FileNotifier,  # now reads configuration["file"]
    upgrade_configuration=upgrade_configuration,
)
```

- Handle every older version: a connection may skip releases.
- The function runs in a process of its own under a time limit, like the factory. It must
  be importable at module level and do no network work.
- Raise `ValueError` when settings cannot be converted. The connection then asks for its
  settings again; nothing stored is lost.
- Without the function, a raised version leaves existing connections waiting for their
  settings to be entered again.

### Try it

Add the project folder with `solarr plugin add /absolute/path/to/solarr-notify-file` and
restart Solarr. `solarr plugin --kind notifier` lists it, and it appears under
Settings → Connect. After each edit, run `solarr plugin update solarr-notify-file --yes`
and restart Solarr: the plugin is rebuilt from the folder whenever its contents changed,
also without a new version number. `update` refuses an edit that would stop saved
connections working, such as a removed setting, and says why; raise the settings version
and convert them ([Change your settings](#change-your-settings)), or pass `--force`
while you try things out.

## Other ways to install

A plugin installed into the Python environment Solarr runs in also loads at startup.
These are not managed: their dependencies share Solarr's, and an upgrade does not keep
them. When one provides the same plugin ID as a managed plugin, the managed one wins.

In a checkout: `uv pip install /path/to/solarr-notify-file`. A later `uv sync` removes it.

In Docker, build on the Solarr image:

```dockerfile
FROM solarr:local
USER root
COPY solarr-notify-file /tmp/plugin
RUN pip install --no-deps /tmp/plugin
USER solarr
```

`--no-deps` keeps the contract package that came with Solarr.

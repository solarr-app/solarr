# ADR-0096: one package per subject, in layers

- Status: accepted; the checks are in place, the modules move next ([#130](https://github.com/solarr-app/solarr/issues/130))
- Date: 2026-12-30
- Scope: the modules in `src/solarr/` and which of them may import which
- Builds on: [ADR-0018](0018-server-plugin-host-before-prowlarr-sync.md) (modular
  monolith), [ADR-0072](0072-python-sdk-and-standalone-cli.md) (the CLI's
  boundary), [ADR-0089](0089-audiobook-media-model-and-first-party-types.md)
  (`solarr.media` stays pure)
- Amends: ADR-0089 Decision 3, only where `media_types.py` is

## Context

`src/solarr/` holds 100 modules side by side, related only by filename prefix.
The native API is split by kind of code: a change to one quality route touches
`routes/quality.py`, `api_models.py` (2,454 lines) and `native.py` (1,138 lines).
`create_app` is one function of 1,116 lines.

No modules import each other in a cycle at import time today. Two pairs do so
through an import inside a function: `media.tv` with `media.tv_catalog`, and
`plugins.registry` with `plugin_channel`. Folders could add them:
importing `solarr.a.b` first runs `solarr/a/__init__.py`, so a package that
re-exports its contents makes every import of one module an import of all of them.

## Decision

### 1. Packages and layers

A package may import packages with a lower layer number, never one with the same or
a higher number. The numbers only sort the packages by what they import today; they
are not ten concepts to learn. Shared modules are described under the table.

| Layer | Package | Holds |
| --- | --- | --- |
| 1 | `quality/` | quality definitions, size limits, languages |
| 1 | `accounts/` | accounts and sessions, per-account preferences |
| 2 | `media/` | media types and claims, reading a file's media facts, what a download contains |
| 3 | `files/` | file records, item state, library folders, subtitle files, publishing files to disk |
| 4 | `policy/` | custom formats, profiles, the grab decision, season packs, release order |
| 5 | `plugins/` | plugin registry, process channel, plugin discovery, managed plugins, and the services over each plugin kind |
| 6 | `system/` | jobs, scheduler, diagnostics, update check |
| 7 | `acquisition/` | search, judging, grabbing, RSS, the download monitor, blocklist, upgrades |
| 8 | `imports/` | importing a finished download, manual import, removing an acquisition with its transfer |
| 8 | `library/` | titles, finding and adding them, root folders, refresh, removal, cleanup, naming, artwork, read model, media type registry |
| 9 | `requests/` | title requests and their status |
| 9 | `compat/` | Sonarr and Radarr surfaces |
| 10 | `api/` | the native API and `create_app` |

Three things stand outside the layers:

- **`storage/` is an adapter.** It imports the packages whose records and ports it
  implements, and they import its stores. Only the packages of layers 1 and 2 do
  not import it. It imports records, ports and pure rules, never a service, and
  nothing from `plugins/`, `imports/`, `requests/`, `compat/` or `api/`.
- **`builtins/`** imports nothing of the application, as before.
- **The top level** keeps the entry points (`cli.py`, `server.py`, `tracer.py`),
  which may import anything, and what several layers share: `host/`,
  `transaction.py`, `events.py`, `changefeed.py`, `queue.py`, `media_kinds.py`,
  `managed_paths.py`, `reserved_paths.py`, `log_text.py`, `bounded_fetch.py`,
  `timestamps.py` and the version (`solarr/__init__.py`, generated `_version.py`).
  Of these, `events`, `changefeed` and `queue` import `media/`, so layers 1 and 2 and
  the other shared modules do not import those three. The others import only each
  other.

`compat/vocabulary.py` stays a leaf that any package but `builtins/`
may import, `storage/` included. An import inside a
function counts for the layers. One under `TYPE_CHECKING` does not, because it never
runs: `blocklist` names a type from the removal code that way.

### 2. No import-time cycles, and empty `__init__.py` files

No modules may import each other in a cycle at import time, directly or through
others. An import from another package also counts as an import of that package's
`__init__.py`, which runs first; a package importing its own modules does not.
Imports inside a function are not counted, which is a limit of the check: one can
still fail at startup if the function runs while a module loads. The two pairs above
may stay.

A package's `__init__.py` holds a docstring and no imports. Callers name the module:
`from solarr.api.app import create_app`. This holds for new packages and for two
that re-exported when this was written:

- **`storage/`.** Importing one store loaded all of them, and with them the
  records of layers 3 to 8. Hundreds of imports the layers allow would have been
  cycles: `library/cleanup` could not use `files/` publication code, because that
  uses a store, which loaded the cleanup store, which loads `library/cleanup`.
- **`plugins/`.** A plugin's worker process loads two host modules today, before
  the plugin's own folder is on the import path (ADR-0082). Inside a `plugins/`
  that re-exports, it would load the registry and plugin discovery too, and
  whatever they import later. `python -m` on the discovery module would also load
  it twice.

For `api/` an existing test requires it:
`test_only_the_composition_root_reaches_into_compat_past_the_vocabulary` counts a
package's `__init__` as imported by everything inside the package, so an
`api/__init__.py` that exports `create_app` would fail it.

`media/` and `host/` keep their exports: they reach nothing in a higher layer.

### 3. The native API is one folder per subject

```
api/
  app.py          create_app: assembly only
  services.py     builds the services
  lifespan.py     startup and shutdown
  kernel.py       the runtime, access rules, error answers
  contract.py     declared errors in the OpenAPI document
  shared.py       models and payload functions with no subject, such as a page
  notifications.py    what a committed import says to notifiers
  http/           web client, compression, body limit, cache and security headers
  quality/
    routes.py     routes and request bodies
    models.py     response models
    payloads.py   domain values to response bodies
```

- A small subject is one file, `api/blocklist.py`. It becomes a folder when that
  file is hard to read.
- A subject may import another subject's `models.py` and `payloads.py`, never its
  `routes.py`. About a dozen models need this, such as the acquisition row and
  the item file, which the library, activity and queue pages all show. Each has
  one home: the subject it describes.
- A request body that two subjects accept goes in the owning subject's `models.py`.
  `BulkRemovalBody` is the one case today.
- `contract.py` finds the errors a route can answer by reading the helpers it calls,
  which it recognises by module prefix. The prefix becomes `solarr.api`, so a helper
  counts wherever it is in the package. This leaves the document unchanged.
- `directory_listing` belongs to the root folders subject.
- `shared.py` is only for what describes no subject. It is not a second
  `api_models.py`.

### 4. Names

A module drops the prefix its folder now states: `acquisition_judging.py` becomes
`acquisition/judging.py`. A module named like its folder is renamed for what it
holds, such as `quality/definitions.py`, because `__init__.py` stays empty.
`managed_plugins/` becomes `plugins/managed/`. The package is `imports/` because
`import` is a keyword.

### 5. How code moves

- `storage/__init__.py` and `plugins/__init__.py` are emptied first, each in a pull
  request of its own.
- Then one package per pull request, with its callers and tests. Nothing is left at
  the old path: no other project imports these modules.
- The API starts with `api.py` moving whole to `api/app.py`. A folder named `api/`
  hides `api.py` as soon as it exists, so this cannot wait until `create_app` is
  split.
- Moves are commits of their own (`git mv` and import changes), so `git log
  --follow` works and a review can skip them.
- `src/solarr/openapi.json` must not change. The docstring of `AddTargetBody` is part
  of it and names `discovery.py`, so that sentence is reworded in a change of its own
  before `discovery.py` moves.
- Loggers that use `__name__` take the new module's name. Fixed names
  (`solarr.acquisition`, `solarr.api`) stay as they are.
- Some code finds modules or files without importing them, and is corrected in the
  same pull request:
  - The web client lookup in `api.py` is relative to that file.
  - The forkserver preload in `plugin_channel.py` names `solarr.plugin_runtime`.
    Python ignores a preload that fails, so a stale name only makes plugins start
    slower.
  - `tests/conftest.py` shares routers between test hosts and looks one level deep
    in `routes/`. It must also find `api/<subject>/routes.py`. If it does not, tests
    still pass and only get slower.
  - `tools/ui_verify.py` holds an import of `create_app` in a string.
  - `tests/test_architecture.py` lists module names. A check that lists an old name
    keeps passing without checking anything, so each is shown to fail on a violation
    after the move.

### 6. Enforcement

`tests/test_architecture.py` gets two checks before the first package moves: no
import-time cycles, and no import against the layers or the `storage/` rule. Both
resolve relative imports, as `_names_imported_by` there does: skipping them hides
most of `media/`, `storage/` and `plugins/`.

The layer check starts with the placement table below, so a module that has not moved
is judged by the package it will be in. Moves can then happen in any order, and each
removes its rows. The one import against the layers, `diagnostics` reading
`format_instant` from `native`, is fixed with the check.

An exception is not added to a list: the module moves, or this ADR changes. That
`storage/` imports no service is left to review, because a name does not say what is
one.

## Placements that are not obvious

The layers were tested against the current import graph before they were chosen.
That graph then has one import against the layers, the last row here:

| Module today | Goes to | Because |
| --- | --- | --- |
| `media_info`, `acquisition_content` | `media/` | media types read them, and they need nothing outside `media/` |
| `import_publication` | `files/` | it puts files on disk and knows nothing of acquisitions |
| `acquisition_removal` | `imports/` | it needs the import code to know which files a transfer still links |
| `metadata`, `default_sources`, `provisioning` | `plugins/` | services over plugin instances, like the indexers and download clients |
| `discovery` | `library/` | it finds and adds titles; `plugin_discovery` is the one that finds plugins |
| `media_analysis` | `library/` | it schedules the reading of files and stores the result; `media_info` does the reading |
| `media_types` | `library/` | it binds library writes and discovery, so it cannot be in `media/` |
| `import_notifications` | `api/`, as `notifications.py` | it calls `compat/`, which only the outermost layer may do |
| `format_instant`, once in `native` | `timestamps.py`, shared | `diagnostics` uses it, and must not import the API |

### Every module that moves

Names are today's. `media/`, `storage/`, `compat/` and `builtins/` stay where they
are, and so do the shared modules in section 1.

| Goes to | Modules |
| --- | --- |
| `quality/` | `quality`, `sizes`, `languages` |
| `accounts/` | `accounts`, `preferences` |
| `media/` | `media_info`, `acquisition_content` |
| `files/` | `files`, `item_state`, `library_folders`, `subtitle_files`, `import_publication` |
| `policy/` | `decision`, `formats`, `profiles`, `release_order`, `season_packs` |
| `plugins/` | `adapter_deadlines`, `configuration_upgrade`, `default_sources`, `download_clients`, `indexers`, `lifecycle`, `managed_plugins/`, `media_servers`, `metadata`, `notifications`, `plugin_channel`, `plugin_discovery`, `plugin_results`, `plugin_runtime`, `provider_status`, `provisioning` |
| `system/` | `diagnostics`, `jobs`, `scheduler`, `update_check` |
| `acquisition/` | `acquisition`, `acquisition_contract`, `acquisition_judging`, `acquisition_monitor`, `availability`, `blocklist`, `completed_downloads`, `rejection_retention`, `repairs`, `rss_sync`, `search_operations`, `search_sweep`, `search_verdict`, `stalled_downloads`, `unused_transfers`, `upgrades` |
| `imports/` | `acquisition_import`, `acquisition_removal`, `import_proof`, `manual_import`, `unit_import` |
| `library/` | `activity`, `artwork`, `catalog_refresh`, `catalog_repair`, `cleanup`, `discovery`, `file_organization`, `library`, `library_removals`, `library_search`, `library_writes`, `media_analysis`, `media_types`, `missing_files`, `naming`, `readmodel`, `scene_numbering` |
| `requests/` | `request_browsing`, `request_identity`, `request_settings`, `request_status`, `title_requests` |
| `api/` | `api`, `api_models`, `native`, `routes/`, `body_limit`, `compression`, `directory_listing`, `frontend_cache`, `import_notifications` |

## Alternatives considered

1. **Only split the large files.** Rejected: 100 modules in one folder would become
   more, still related only by prefix.
2. **Folders by kind of code (`routes/`, `models/`, `services/`).** Rejected: this is
   what `routes/`, `api_models.py` and `native.py` already do. One change would
   still touch three distant places.
3. **Vertical slices, with each subject's routes, service and store in one folder.**
   Rejected: compatibility surfaces, CLI and native API share the same services, and
   the stores share one schema and one transaction. The layers would become a
   convention inside each folder that is hard to check.
4. **Workspace packages, as for the parser.** Rejected: they are for code with other
   consumers. These modules have none, and each would need a version and a build.
5. **Remove the `storage/` exception by moving records and ports into a package of
   their own.** Rejected for now: it separates each record from the code that gives it
   meaning, and the cycle check already prevents the failure. It can be done
   later without moving anything else.

6. **Fewer, broader layers.** Rejected: `quality/` and `policy/` cannot merge, because
   `media/` is between them, and most other neighbours are apart for the same reason.
   Broad layers would need rules about which packages inside one may import each other,
   which is what the numbers already say.
7. **Split `plugins/` into the plugin runtime and the services over it.** Not now:
   both are one subject, and nothing needs the difference yet.

## Consequences

- Where a module lives says what it may depend on, and a wrong import fails a test
  instead of appearing as an `ImportError` at startup.
- Imports get longer, and most open branches will conflict with a move. Moves are
  therefore small and merged quickly.
- `git blame` follows a module that moves whole. For what comes out of
  `api_models.py`, `native.py` and `api.py` it needs `-C`.
- Splitting the largest classes (`ImportPlacement`, `LibraryStore`,
  `ManualImportService`, `TvModule`, `UpstreamImporter`) is separate work. This
  record only says which package each is in.
- ADRs written before this one keep the old paths. `docs/architecture.md` describes
  the layout as it is built.

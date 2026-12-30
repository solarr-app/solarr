# Architecture reference

Read when changing a module boundary or contract. Product direction is in
[PLAN.md](../PLAN.md), UI conventions in [DESIGN.md](../DESIGN.md), and detailed
rationale in the [ADRs](adr/README.md).

## Host and transports

Solarr is a modular monolith. One long-running host owns process lifecycle,
write coordination, jobs and plugin lifecycle. Native `/api/v1`, CLI and
Sonarr/Radarr compatibility transports call shared application modules.
Transports do not call each other through loopback HTTP. FastAPI, Starlette,
CLI and ORM values stop at their owning adapters (ADR-0018).

The application in `src/solarr/` is structured into one package per subject across
ten downward-only layers (`quality/`, `accounts/` → `media/` → `files/` → `policy/`
→ `plugins/` → `system/` → `acquisition/` → `imports/`, `library/` → `requests/`,
`compat/` → `api/`). `storage/` is an adapter outside the layers (never importing
`plugins/`, `imports/`, `requests/`, `compat/` past `vocabulary`, or `api/`),
`builtins/` imports nothing from the application, and the top level holds only entry
points (`cli.py`, `server.py`, `tracer.py`) and cross-layer shared modules. Inside
`api/`, `app.py`, `services.py`, `lifespan.py`, and `http/` own composition and HTTP
concerns, and each native API subject keeps its routes, response models, and payload
projections together. Packages keep `__init__.py` free of re-exports (except `host/`
and `media/`). [ADR-0096](adr/0096-application-package-layout.md) records the rules;
`tests/test_architecture.py` enforces them.

Compatibility adapters preserve upstream behavior within qualified surfaces,
including authentication, error, casing and pagination quirks. Durable integer
IDs are surface-scoped, allocated on writes and never reused (ADR-0025).
Recorded traffic and pinned upstream contracts establish compatibility;
release claims are limited to tested versions/workflows. Prowlarr sync
provisions ordinary indexer instances; Prowlarr is not an Indexer plugin.

## Media model

A `LibraryTarget` is a series or movie work, or one audiobook recording. A `MediaItem` is the smallest unit
independently monitored, searched, graded, downloaded, imported and upgraded:
an episode, a movie-edition slot or an audiobook edition. One movie normally has one default item;
independently managed editions have separate items (ADR-0015).

Media-type modules own plausible-target discovery, parser contexts, target
expansion and target-local claims; metadata mapping; numbering/matching;
naming; and calendar semantics. Core coordinates an unordered claim set and
owns shared quality, formats, queue, clients, import, history and notifications.
Media differences stay behind the module interface, including item grouping
(ADR-0036), what a file deleted outside Solarr unmonitors (ADR-0078) and configurable naming schemes (ADR-0050: modules declare template
fields, tokens and examples; the host stores and applies them); core and
browser do not infer media rules from labels.

How a finished transfer's files group into import units, and the title folder
and file names of each unit, come from the optional `ContentClassifier` facet
(ADR-0091). A module without it gets the video behaviour: one file per unit,
named by its `import_layout`. The host owns where the title's folder is, and
publishes a unit of several files whole, through a journal that a restart or a
repeated manual import finishes. Organize does not move such a unit yet.

A media type states whether the host acquires for it, and the host skips one that
does not in search, RSS and upgrades (ADR-0089). Audiobooks are acquired
(ADR-0092); the compatibility surfaces do not list them (ADR-0090).

Cleanup judges a title only with a media server whose history covers its kind:
the module states the kind, the server's plugin manifest names the ones it
covers, and a manifest naming none means films and series (ADR-0053).

## Parser

The independently versioned `solarr-parser` package has a pure function core,
zero runtime dependencies and no IO or application imports. Corpus fixtures
are language-neutral YAML/JSON; other consumers can use them directly.
Audiobook names are read by the separate `audiobook_parser` its root exports, which
reports facts; the application grades and matches them (ADR-0095).

A caller that knows its kind uses `tv_parser` or `movie_parser` (ADR-0097). The shared
functions below read both kinds together. Matching uses them, since a reading of the
other kind is evidence of which title a name means.

`parse()` / `parse_path()` return primary interpretations;
`parse_candidates()` / `parse_path_candidates()` preserve alternatives.
Neutral discovery supplies no context. Library-backed parsing supplies one
`TitleContext` per target per call; context can add/rank interpretations but
never filter neutral candidates or classify media kind. Modules evaluate
competing targets independently and make claims (ADRs 0010–0011, 0015).
Scene exceptions and aliases are data. Public distribution timing is a product
decision, separate from independent build/install qualification.

## Clients

`solarr-sdk-python` is generated from the native OpenAPI document. `solarr-cli`
builds its requests from those models and imports nothing of the application,
which adds `serve`, `import`, `catalog`, `parse` and `--database` to the same
command through an entry point. Answers are printed as the host sent them
(ADR-0072).

## Plugins

`solarr-plugin-api` contains public kind-specific contracts without application,
transport, ORM or migration types. Add contracts when a real vertical slice
can exercise them, rather than a universal Plugin interface (ADR-0018).

Python package entry points are authoritative discovery, read from the Python
environment and from the folder of each managed plugin, which `solarr plugin`
installs with its own dependencies (ADR-0082). When a plugin ID repeats, a
built-in wins, then a managed plugin, then the environment; two copies from the
same place are both quarantined. A managed folder goes first on the import path
of that plugin's inspection child and worker, never the host's, so plugins can
use different versions of one dependency. Built-ins and
separately installed adapters take identical discovery, manifest, validation,
configuration, secret, lifecycle, diagnostic and conformance paths. Generic
host modules never import concrete built-ins or branch on plugin IDs; built-in
adapters never import application modules.

Manifests declare identity, contract/implementation versions, capabilities,
configuration-schema version and secrets. Installed code, configured instances
and running adapters are distinct; the host owns normalized configuration and
lifecycle. Future drop-in discovery must normalize to the same registry.
Installed plugins run in supervised worker processes and built-ins on host
threads, behind one channel that bounds every call (ADR-0067). Neither is a
sandbox: plugins are trusted code. They receive no arbitrary routers, ORM
sessions, migrations or unmanaged scheduler threads.
Retained credentials cannot silently change recipients (ADR-0041).

## Storage and work lifecycle

SQLite uses WAL, one host process, one ASGI worker and one write coordinator
for live writes. Host-owned Alembic migrations define the unified schema;
plugins do not own tables or migrations. Sonarr/Radarr schemas are importer
inputs, not Solarr's storage model (ADR-0018).

pysqlite opens a transaction only before DML, so a read's statements each see
the latest commit. A reader that spans several statements uses
`storage.snapshot.read_snapshot`: an explicit deferred `BEGIN` gives it one WAL
snapshot, closed when the read returns, and `query_only` refuses writes,
because a snapshot that writes after another commit fails with
`SQLITE_BUSY_SNAPSHOT`. There is no engine-wide `BEGIN`; read-then-write
sessions keep the lazy write transaction and read in one statement where a
split read could mix commits.

Offline migration/recovery and direct-database tracers acquire exclusive
ownership and refuse writes while the host owns the database. Stateful CLI
operations normally use native HTTP; failed HTTP never falls back to SQLite.
PostgreSQL remains a future adapter, not a promised capability.

The durable acquisition queue is the restart-safe work list. A host monitor
reconciles completed downloads at startup and every 60 seconds via idempotent
import. Invalid completed transfers retain data for explicit recovery/removal
(ADR-0040). Live optional download telemetry is distinct from durable queue
state: a completed transfer is not an imported acquisition, and reading
downloads never changes acquisition state.

## Browser and distribution

The React/TypeScript SPA uses TanStack Router for navigation/URL state and
TanStack Query for remote state; loaders prefetch those same queries. The
generated client follows native FastAPI OpenAPI. Business rules and durable
state stay in Python; missing capabilities are added to the native API.
The browser does not call compatibility APIs or own a second backend.

React Aria behavior is wrapped by Solarr-owned components; semantic Tailwind
tokens, localization and accessibility follow DESIGN.md. SSE carries cache
invalidation, with polling as the fallback (ADR-0037). Large collections use
pagination or virtualization.

Vite+/TanStack Start SPA builds run in the pinned pnpm/Node workspace. Node is
build tooling only: Docker and Python distributions serve built assets from
one FastAPI host (ADRs 0030, 0033). Python uses uv, ty, Ruff,
SQLAlchemy and Alembic. Linux CPython uses Uvicorn's uvloop/httptools
accelerators; measure flows with the [benchmarks](../benchmarks/README.md).

Consult the [decision index](adr/README.md) before changing these boundaries.

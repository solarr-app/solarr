# ADR-0018: make the server a plugin host before Prowlarr sync

- Status: accepted; Phase 1C.2b implemented and qualified
- Date: 2026-08-21
- Scope: server process model, plugin contracts, built-in integrations, CLI
  ownership, Prowlarr provisioning, and Phase 1C.2 sequencing
- Amends: PLAN.md §§4.1, 4.4–4.7 and ADR-0017 Decision 1
- Builds on: ADRs 0014–0017
- Partly superseded by: [ADR-0067](0067-out-of-process-plugin-execution.md): plugins run
  out of process; Decision 4's in-process paragraph
  and rejected alternative 11 no longer hold
- Amended by: [ADR-0082](0082-managed-plugins.md): plugins can also be installed
  in their own folders, and a repeated plugin ID follows an order of precedence

## Context

Phase 1C.1 provides useful persistent library and parser operations, but each
CLI invocation opens SQLite directly and then exits. Prowlarr application sync
cannot be added to that process model: Prowlarr actively calls a long-running
Sonarr- or Radarr-shaped HTTP application and expects durable remote indexer
resources.

Prowlarr `develop` at commit
[`30342639`](https://github.com/Prowlarr/Prowlarr/tree/30342639a89e76cfd2179e1346f967a4356d1121)
uses the following receiver operations for both its Sonarr and Radarr
application adapters:

- `GET /api/v3/indexer`, `/api/v3/indexer/{id}`, and
  `/api/v3/indexer/schema`;
- `POST /api/v3/indexer/test` and `POST /api/v3/indexer`;
- `PUT` and `DELETE /api/v3/indexer/{id}`;
- `X-Api-Key` request authentication; and
- an `X-Application-Version` response header during the application test.

The pinned
[Sonarr proxy](https://github.com/Prowlarr/Prowlarr/blob/30342639a89e76cfd2179e1346f967a4356d1121/src/NzbDrone.Core/Applications/Sonarr/SonarrV3Proxy.cs)
and
[Radarr proxy](https://github.com/Prowlarr/Prowlarr/blob/30342639a89e76cfd2179e1346f967a4356d1121/src/NzbDrone.Core/Applications/Radarr/RadarrV3Proxy.cs)
also retry create or update after a validation response using
`forceSave=true`. Controlled traffic fixtures must cover that path rather than
assuming only the first request.

Its
[Sonarr adapter](https://github.com/Prowlarr/Prowlarr/blob/30342639a89e76cfd2179e1346f967a4356d1121/src/NzbDrone.Core/Applications/Sonarr/Sonarr.cs)
and
[Radarr adapter](https://github.com/Prowlarr/Prowlarr/blob/30342639a89e76cfd2179e1346f967a4356d1121/src/NzbDrone.Core/Applications/Radarr/Radarr.cs)
construct `Torznab` or `Newznab` definitions whose endpoint and API key point
back through Prowlarr. Their HTTP proxies then create, inspect, update, and
delete those definitions in the remote application. Source characterization is
not a substitute for the controlled traffic capture required by Phase 1C.2c.

This is also the first application integration. If its concrete implementation
is imported directly by the server, persisted in bespoke tables, or reached by
a Prowlarr branch in search, PLAN.md Principle 3 would be aspirational rather
than architectural. Conversely, exposing arbitrary FastAPI routers, ORM
sessions, scheduler hooks, and storage migrations as one universal plugin
interface would make a shallow and unsafe seam.

The server process model and the plugin interface therefore have to be decided
before implementing the Prowlarr endpoints.

## Decision 1: one modular monolith owns the live application

Solarr runs as one long-lived modular monolith. The **Solarr host** is that
runtime. Its deliberately shallow composition root assembles focused modules
that collectively own:

- configuration, authentication, startup, shutdown, and health;
- migration and live database ownership;
- the serialized SQLite write path;
- native and compatibility HTTP transports;
- durable jobs, scheduling, retries, and cancellation;
- plugin discovery, compatibility checks, activation, and diagnostics; and
- construction of application modules and storage adapters.

These responsibilities do not become methods on one host object. Write
coordination, plugin registry/lifecycle, provisioning, jobs, and each transport
remain deep modules behind narrow interfaces; the composition root only wires
and closes them.

FastAPI and Starlette are transport implementation details. Native and
compatibility routes invoke the same transport-independent application modules;
compatibility routes do not call the native HTTP interface through loopback.
Domain and plugin contract values contain no FastAPI, Starlette, CLI, SQLAlchemy,
or Alembic types.

SQLite deployments run exactly one Solarr process and one ASGI worker. The host
acquires a crash-recoverable exclusive database ownership lease before
migration or mutation and owns every live write through one write-coordination
seam. Another host or worker fails before touching the database. Multi-worker
SQLite operation is rejected until cross-process coordination exists;
PostgreSQL may later supply another storage adapter without changing the
application interfaces.

The existing parser, target-local media-claim, and module-owned record seams
remain unchanged. `LibraryStore` is not wrapped in a speculative generic
repository interface while SQLite is its only adapter.

## Decision 2: plugin contracts live in one independent package

Phase 1C.2b introduces an independently buildable and versioned workspace
package named `solarr-plugin-api`, imported as `solarr_plugin_api`.

Dependency direction is:

```text
solarr application ───────► solarr-plugin-api
built-in adapters ────────► solarr-plugin-api
external adapters ────────► solarr-plugin-api
solarr-plugin-api ──X─────► solarr application or its frameworks
```

The package contains immutable common values, plugin manifests, configuration
and secret descriptors, capability declarations, and kind-specific contracts.
It has no runtime dependencies in its first slice and cannot import `solarr`,
FastAPI, Starlette, Pydantic request models, SQLAlchemy, or Alembic. It is
release-qualified independently. Public registry publication remains a human
decision when a real external consumer needs it; existence in the workspace is
not a publication commitment.

There is no universal `Plugin` contract with optional methods for every kind.
Each integration kind gets its own interface only when a vertical slice can
exercise representative adapters and a reusable conformance suite. Phase 1C.2b
adds only the `Indexer` contract, justified by Torznab and Newznab adapters.
Download-client, notifier, metadata-provider, and import-processor contracts
land with their own slices instead of being guessed now.

The existing `MediaTypeModule` is a qualified application seam, not yet an
installable third-party plugin contract: persistence and CLI operations still
have explicit movie/TV adapters. Before adding a third persisted media type, a
separate decision must either externalize its persistence and lifecycle or
state why repository modules remain sufficient. Phase 1C.2b does not falsely
advertise dynamic media-type installation.

## Decision 3: built-ins have no privileged path

Installed distributions advertise adapters through one versioned package-
metadata entry-point group. Every loaded factory supplies a `PluginManifest`
containing at least:

- a globally stable plugin ID;
- contract kind and supported contract version;
- implementation and configuration-schema versions;
- declared capabilities; and
- configuration fields with explicit secret marking.

The root Solarr distribution may ship the first built-in implementations, but
it advertises them through the same entry-point metadata as a separately
installed adapter. The host never imports or constructs a concrete built-in
directly. A future local drop-in mechanism must normalize to the same manifest,
registry, validation, and lifecycle; it does not define a second interface.

Shipping an adapter in the root distribution is only a packaging choice.
Built-in adapter modules may import `solarr-plugin-api`, the standard library,
and their protocol dependencies, but not Solarr application modules. A separate
built-in distribution is deferred until optional unbundling or dependency
conflicts provide concrete leverage.

The registry rejects malformed manifests and unsupported contract versions.
All definitions sharing a duplicate plugin ID are quarantined and reported;
discovery order never chooses a winner. Missing, incompatible, or broken plugin
code does not delete its durable instances. Those instances remain visible as
unavailable so reinstalling compatible code can recover them.

Built-in and external adapters receive identical:

- manifest and configuration validation;
- secret handling and redaction;
- activation, error containment, and health reporting;
- capability lookup and instance resolution; and
- kind-specific conformance tests.

Architecture tests prohibit concrete built-in imports and plugin-ID dispatch in
generic host/application modules. Protocol literals may be translated only in
the compatibility adapter that owns that external protocol.

## Decision 4: code, configuration, and running adapters are distinct

A plugin adapter is installed code. A plugin instance is durable configuration
selecting that adapter. A running adapter is the host-owned realization of one
configuration generation. One adapter may back many independently configured
instances.

The host persists normalized, versioned plugin-instance configuration and
management provenance rather than treating a raw upstream payload as its
authoritative model. Complete replacement validates before one transaction,
matching the aggregate rule established in ADR-0017. Installed code is
discovered once at startup; installation and upgrade require restart. Hot code
loading is not promised.

The first slice does not execute adapter-supplied configuration migrations. If
installed code cannot consume a stored configuration-schema version, the host
preserves that instance and reports it unavailable. A validated complete
replacement may move it to a supported version; a future need for automated
configuration migration requires another explicit contract.

The host owns secrets and never emits secret plaintext through HTTP, CLI JSON,
logs, errors, or diagnostics. A compatibility adapter may preserve a required
secret field descriptor or redacted sentinel; controlled traffic decides its
exact representation. The first local implementation may rely honestly on
database and filesystem permissions for at-rest protection; encrypting with a
key stored beside the database would not provide meaningful isolation. An
adapter receives only the secrets for its own instance while it is being
activated or tested.

Plugins do not receive SQLAlchemy sessions, create tables or Alembic revisions,
mount arbitrary HTTP routes, persist Python callables, or create unmanaged
scheduler threads. Host facts such as enabled state, policy, health, job
history, and management provenance remain typed host records. A real need for
queryable plugin-owned state will require another evidenced interface decision.

Plugins continue to run in-process and are fully trusted code. The interface
provides locality and substitutability, not a security sandbox.

> **Superseded in part by [ADR-0067](0067-out-of-process-plugin-execution.md)
> (2026-10-19).** Plugins run in supervised worker processes behind
> one host call channel, so none can stall the host. They remain fully trusted
> code; the narrow surface above (no sessions, tables, routes or scheduler
> threads) stands.

## Decision 5: Prowlarr provisions ordinary indexer instances

Prowlarr is not an `Indexer` plugin. The Sonarr- and Radarr-shaped Prowlarr
receivers are compatibility adapters that translate upstream payloads into
native indexer-provisioning commands.

```text
Prowlarr HTTP request
        │
        ▼
Sonarr/Radarr compatibility adapter
        │ normalized provision/test/update/remove command
        ▼
Indexer provisioning module
        │ durable plugin instance + compatibility provenance
        ▼
Indexer registry
        ├── built-in Torznab adapter
        ├── built-in Newznab adapter
        └── separately installed Indexer adapter
```

Only the compatibility adapters know Prowlarr field names or map upstream
implementation literals such as `Torznab` and `Newznab` to stable plugin IDs.
Search and acquisition later resolve configured instances by contract and
capabilities, never by Prowlarr, plugin-ID, or media-kind branches.

`POST /indexer/test` validates an ephemeral configuration and performs a
bounded adapter probe without persistence. Create, update, and delete cross the
same provisioning interface and write coordinator as native operations. The
compatibility adapters return stable integer resource IDs and preserve the
exact status, error shape, and response headers required by characterized
Prowlarr traffic. A compatibility version header may emulate the supported
Sonarr/Radarr version independently of Solarr's native product version.

Sonarr and Radarr application entries remain independent compatibility
resources in Phase 1C.2c. They may have different categories, flags, policy, and
remote IDs. Solarr records enough normalized endpoint and management provenance
to correlate them later, but does not merge resources by display name or an
inferred common identity. The Phase 1C.3 search tracer supplies the evidence for
any endpoint deduplication policy.

> **Instance names (2026-10-18).** The native surface refuses a new
> instance, or a rename, whose name another instance of the same kind already
> holds, compared as format and profile names are (Unicode-normalized, trimmed,
> case-folded). An existing duplicate is left in place and stays editable under
> its own name: upstream's `ProviderControllerBase` validator would refuse any
> edit of a duplicate, but a host cannot rename what a person or a sync client
> chose, and refusing an unrelated edit over a clash it did not cause is the
> more surprising failure. The compatibility surfaces keep upstream's own rule,
> scoped to their own resources so one definition synced to both is still two
> instances: a case-insensitive repeat answers `400` "Should be unique"
> (`PredicateValidator` on `Name`), and `forceSave` does not skip it, because
> upstream's shared validator runs on every create and update and `forceSave`
> skips only the connection test.
>
> The native refusal is `422` with a coded `detail`
> (`{"code": "name_taken", "name", "message"}`), so the web UI says it at
> the name field even for a clash its own list could not see.

## Decision 6: the server becomes the live CLI target

Phase 1C.2b adds `solarr serve`. Once the host exists, stateful user-facing CLI
commands target its native `/api/v1` HTTP interface rather than opening the
live database. Pure `solarr parse` remains local because it has no state or IO.

For the Phase 1C.2b tracer, stateful commands resolve the server as explicit
`--server URL`, then `SOLARR_URL`. Omitting both is a usage error; no default
port is claimed while users may still run existing *arr daemons during
migration. Commands read the API key from `SOLARR_API_KEY`, not a
process-visible command argument. Supplying `--database` explicitly selects
offline direct-database behavior; `--server` and `--database` are mutually
exclusive. An unavailable server or failed authentication exits non-zero and
never falls back to SQLite.

Direct database migration, recovery, and the Phase 1B/1C.1 tracers remain
explicit offline operations. They must acquire the same exclusive database
ownership lease and refuse to mutate a database owned by a running host. The
current `--database` grammar is not a supported concurrent writer alongside
`solarr serve`.

This pulls only the native operations required to preserve existing CLI
behavior into Phase 1C.2b. Full native API breadth remains Phase 1D.

## Decision 7: split Phase 1C.2 at its new evidence seams

> **Amended by ADR-0020:** Phase 1C.3 now executes before Phase 1C.2c. The
> acquisition tracer searches through a natively configured Torznab/Newznab
> instance; Prowlarr sync follows 1C.3 qualification. Slice IDs are unchanged.

Phase 1C.2 proceeds through three independently qualified bullets:

1. **1C.2a — architecture decision:** accept this server/plugin-host model and
   record its domain language before implementation;
2. **1C.2b — plugin-host tracer:** implement `solarr-plugin-api` with only the
   first `Indexer` contract, same-path built-in and external discovery, the
   Solarr host, one SQLite writer, server-backed existing CLI operations, and
   controlled probe/search conformance for Torznab, Newznab, and an external
   fake; and
3. **1C.2c — Prowlarr sync tracer:** capture current traffic and implement the
   narrow Sonarr/Radarr indexer compatibility adapters, durable managed indexer
   instances backed by the already qualified Torznab/Newznab adapters, against
   a controlled Prowlarr.

Phase 1C.3 remains the first complete search → decision → grab → import → rename
tracer. Full Sonarr/Radarr compatibility remains Phase 2; Phase 1C.2c pulls
forward only the exact indexer operations Prowlarr needs.

## Rejected alternatives

1. **Keep contracts inside `solarr`.** External adapters would depend on the
   complete application and could easily import private implementation.
2. **Publish one package per plugin kind.** This adds release machinery without
   more isolation than one dependency-light contract package provides.
3. **Construct built-ins directly in the composition root.** Matching method
   shapes would not make the discovery, validation, lifecycle, or failures
   equivalent to external adapters.
4. **Use one universal plugin interface.** Unrelated optional operations make a
   shallow interface almost as complex as every implementation combined.
5. **Make Prowlarr an indexer plugin.** Prowlarr provisions Torznab/Newznab
   instances; it is not what the acquisition module searches.
6. **Allow plugin-supplied HTTP routers.** That exposes Starlette as a public
   contract and lets plugins bypass host authentication, transactions, and
   compatibility rules before a second HTTP extension justifies the seam.
7. **Give plugins arbitrary database migrations or scheduler access.** That
   fragments schema and lifecycle ownership before any plugin requires it.
8. **Persist raw Prowlarr JSON as the core indexer model.** Transport quirks
   would leak into search, policy, and every later configuration interface.
9. **Merge Sonarr/Radarr sync records immediately.** Their distinct Prowlarr
   application mappings and policy fields make identity a question for observed
   acquisition behavior, not names.
10. **Let CLI and server write SQLite independently.** WAL reduces lock errors;
    it does not provide one application-level transaction order or lifecycle.
11. **Use out-of-process plugins in Phase 1.** It contradicts the accepted
    in-process trust model and adds RPC/versioning machinery without evidence.
    *Superseded by [ADR-0067](0067-out-of-process-plugin-execution.md):*
    the stalled-adapter reproduction is that evidence.

## Acceptance gates

### Phase 1C.2b plugin-host gate

- `solarr-plugin-api` builds and clean-installs independently and has no
  forbidden dependency direction.
- A clean-installed Solarr wheel discovers built-in Torznab and Newznab only
  through package entry points.
- A separately built and clean-installed fake `Indexer` adapter is discovered,
  configured, tested, and invoked without editing Solarr source. Every public
  `Indexer` operation, including a controlled search returning normalized
  release values, crosses the same conformance suite for Torznab, Newznab, and
  the external fake.
- Duplicate IDs, incompatible contract or stored configuration-schema versions,
  malformed manifests, invalid complete configuration, missing code, and
  activation failure have deterministic, secret-safe outcomes.
- Architecture tests reject application imports from `solarr-plugin-api` and
  built-in adapter modules, framework/ORM types across the plugin seam, and
  direct concrete-plugin imports in generic modules.
- The ownership lease is acquired before migration or mutation. A second host
  or worker and an offline CLI mutation fail before touching an owned database;
  abrupt process death releases the lease so a fresh host can recover.
- Real concurrent native HTTP writes are serialized. One failed transaction
  rolls back without poisoning the write coordinator, and a later write
  succeeds. `solarr serve` also shuts down cleanly.
- Existing stateful CLI behavior succeeds through real authenticated native
  HTTP with documented server-selection precedence. Unavailable/authentication
  failures never fall back to SQLite; explicit offline and pure-parser behavior
  remain local.

### Phase 1C.2c Prowlarr gate

- The characterized request/response fixtures are pinned to the observed
  Prowlarr version and cover schema, test, create, list/read, update, delete,
  and the `forceSave=true` retry for both application surfaces.
- A controlled Prowlarr instance performs those operations over a real network
  against the installed Solarr server with `X-Api-Key` authentication.
- Test requests do not persist; writes are atomic; managed instances and remote
  IDs survive server restart; deletes cannot remove unmanaged instances.
- Sonarr/Radarr payload types and Prowlarr field names stop at compatibility
  adapters. The provisioning module and indexer contract remain neutral.
- Synced Torznab/Newznab instances resolve through the same registry and
  conformance interface as the external fake adapter.
- Secret plaintext is absent from responses, CLI output, logs, diagnostics, and
  failure messages. Any compatibility field or redacted sentinel matches the
  controlled upstream behavior.

# ADR-0067: plugins run out of process, behind one supervised call channel

- Status: accepted (phase 1, 2026-10-19). Phase 2 implemented
  Decisions 1–5 on 2026-10-25; Decisions 6–7 are sketches that phase 3 specifies with their
  first plugin use case. Decision 2 amended 2026-11-28: built-ins run
  on host threads; workers are for plugins from other distributions. Decision 3
  amended 2026-12-27: a connection's own timeout can raise its limits.
  Media-server worker pool raised from 1 to 4 by
  [ADR-0101](0101-external-media-server-accounts.md) (2026-12-31) so a slow
  activity scan cannot stall sign-in or Quick Connect.
- Review finding:
  R03 (explicit plugin execution contract)
- Supersedes: [ADR-0018](0018-server-plugin-host-before-prowlarr-sync.md)
  Decision 4's last paragraph ("Plugins continue to run in-process") and its
  rejected alternative 11 ("Use out-of-process plugins in Phase 1"). The rest
  of ADR-0018 stands, including the narrow typed surface: no ORM sessions,
  tables, migrations, routes or scheduler threads for plugins.
- Amends: [ADR-0044](0044-durable-search-operations-and-transfer-ownership.md)
  Decision on adapter calls: the per-call spawned process becomes one
  implementation of the channel below, then is replaced by instance workers.

## Problem

**Maintainer direction (2026-10-11):** a plugin must never stall Solarr.
Plugins run as separate processes, can call Solarr's core services, and can
extend Solarr through lifecycle hooks.

Today only the automatic acquisition paths are bounded. Every other plugin
call runs the adapter on the caller's own thread, with no deadline. A plugin
that stops answering (a TCP connection that never closes, a lock, a bug) holds
that thread, and every lock or single-worker queue the thread holds, forever.

### Inventory of plugin calls (at 940048a)

| Kind | Call | Callers | Execution today | Bound |
| --- | --- | --- | --- | --- |
| Indexer | `search_with_timeout` | automatic search, sweep (`acquisition.py:1167`) | per-call spawned process (`adapter_deadlines.call_with_timeout`) | 30 s per indexer, shared by its queries; 8 process-wide slots |
| Indexer | `read_capabilities` | before a bounded search (`indexers.py:206`) | spawned process; answer adopted by the host's copy, TTL 7 days | half the search budget |
| Indexer | `adopt_capabilities` | after a capabilities read, and on a copy while another read is in flight (`indexers.py:199,214,217`) | in-process, caller's thread (plugin code on the host's adapter) | none |
| Indexer | `recent` | RSS sync (`rss_sync.py:262`) | spawned process | `FEED_DEADLINE` 30 s |
| Indexer | `search` | manual (interactive) search (`acquisition.py:1161`) | in-process daemon thread (`_bounded_call`) | caller waits ≤ 30 s; the thread is kept until the plugin returns |
| Indexer | `minimum_seeders` | release judging (`acquisition.py:1420`) | in-process, caller's thread | none (local value, no I/O in built-ins) |
| Download client | `add_with_timeout` | automatic grab (`acquisition.py:1616`) | spawned process; late handle kept through `on_late` | 30 s |
| Download client | `add` | manual grab (`acquisition.py:1610`) | in-process thread (`_bounded_call`) | caller waits ≤ 30 s; thread kept |
| Download client | `status` / `inspect` | monitor, detail read, compat queue (`acquisition.py:1700,1858`, `compat/queue.py:469`) | spawned process | 30 s; compat queue 4 s |
| Download client | `remove` | blocking, replacing (`acquisition.py:1771`) | spawned process | 30 s |
| Metadata | `lookup` | add title (`discovery.py:188`), compat add/lookup (`compat/writes.py:221,283`), artwork (`artwork.py:386`), catalog refresh (`catalog_refresh.py:317`) | in-process, caller's thread | **none** |
| Metadata | `search` | discovery search (`discovery.py:159`) | in-process | **none** |
| Notifier | `notify` | every committed event (`api.py:2205` → `NotifierService.dispatch`) | in-process, 2-worker pool, notifiers walked in turn | **none** |
| Media server | `snapshot` | cleanup scan (`cleanup.py:247`), a generic job | in-process on the one generic job worker | **none** |
| All kinds | `probe` (saved) | health checks (`diagnostics.py:666`) | in-process daemon thread | check waits ≤ 15 s; thread kept |
| All kinds | `probe` (candidate) | settings *Test*, Prowlarr `POST indexer/test` | in-process, request thread | **none** |
| All kinds | factory (activation) | startup `_realize`, save (`lifecycle._persist`), *Test* | in-process; on save **inside the host write lock** | **none** |

### Stalled-adapter reproduction

[`tests/test_plugin_stall_reproduction.py`](../../tests/test_plugin_stall_reproduction.py)
runs a plugin that blocks until released, against each in-process path, and
asserts the host answers within 0.2 s. Each is `xfail(strict=True)` and fails
on the assertion, not on setup:

- metadata `resolve` and `discover`: the caller never returns;
- saved-instance `probe` and candidate `test`: the caller never returns;
- notifier: a stalled first notifier keeps a dispatched event from a second,
  healthy notifier (one broadcast walks them in turn);
- media-server `snapshot`: the caller never returns;
- activation: while a factory blocks inside `service.add`, an unrelated
  `WriteCoordinator.run` never acquires the lock, so **every database write in
  the host stops**.

A passing test records the manual-search behavior: `_bounded_call` raises
`TimeoutError` at its budget, but the `solarr-adapter-call` thread stays alive
until the plugin returns.

Consequences read from the code, not separately reproduced:

- Catalog refresh runs on the scheduler's single thread
  (`scheduler.py:_run`), so a stalled metadata lookup also stops RSS sync and
  the missing-search sweep, and `Scheduler.shutdown` joins that thread without
  a timeout (`scheduler.py:105-112`), so shutdown hangs.
- A cleanup scan occupies the generic job lane's one worker
  (`jobs.py:106`), so a stalled media server also stops health evaluation and
  compat commands.
- Synchronous FastAPI routes and compat `run_in_threadpool` calls share
  AnyIO's 40-token thread limiter; each stalled *Test* or lookup request holds a
  token, and forty of them stop every synchronous route.
- Two stalled notifications occupy both notifier workers, so no later event is
  delivered, and `NotifierService.shutdown` waits for them
  (`ThreadPoolExecutor.shutdown(wait=True)`, called from `api.py:2417`), so
  shutdown hangs on a stalled notifier too.

The bounded paths have their own costs. A per-call spawn measured ~120 ms on
the development host (start the interpreter, import the adapter module, pickle
the adapter), which is why searches share eight slots and why capabilities
need the TTL adoption workaround in `IndexerService._refresh_capabilities`. A
result that arrives after the parent stopped reading kills the child on a
`BrokenPipeError` traceback in the server log.

## Decision 1: every plugin call crosses one host-owned call channel

All plugin code, including factories and probes, is reached only through a
`PluginChannel` owned by the plugin lifecycle (`solarr.lifecycle`), never by
calling the adapter object:

```text
call(instance, generation, method, arguments, *, deadline, on_late=None) -> result
activate(instance, generation, configuration, *, deadline) -> ready | refusal
release(instance, generation)
```

The host never holds an adapter object. Services (`IndexerService`,
`MetadataProviderService` and the rest) keep their typed methods and pass
through the channel; callers do not change. `activate` runs outside the write
lock. Saving an instance validates the configuration, activates it on the
channel with its own deadline, then writes the row under the lock and swaps the
running generation. The swap is a compare-and-set on the generation the save
started from: when two saves of one instance race, the one whose base
generation is no longer current is refused as a conflict, and its worker is
released. An activation abandoned for any reason (deadline, refusal, conflict,
shutdown) releases its worker too, so no orphan generation keeps running. Startup activates stored instances concurrently and does
not wait for them; until an instance is ready, it reads as *starting*, and a
call fails as unavailable. A call refused because its instance is still
*starting* is not a provider failure: it does not count toward ADR-0059
indexer back-off or failure history. Built-ins take the same path (ADR-0018 Decision 3).

## Decision 2: one supervised worker process per running instance

A running instance (one configuration generation) is one long-lived worker
process holding its adapter. The host supervisor starts it, frames requests and
answers on a pipe with call IDs, and replaces it on a new generation.

- **Start method:** `forkserver` on Linux, preloaded with `solarr_plugin_api`
  and the discovered plugin modules, so a worker starts without re-importing
  the application; `spawn` where forkserver is unavailable; never `fork` (the
  host is multi-threaded). Preloading runs plugin import code, which can stall
  too: the forkserver's start is bounded (15 s), and a plugin whose module
  does not import in time is left out of the preload and its workers use
  `spawn`, so one slow import neither stalls startup nor other plugins.
- **State:** an adapter keeps its state across calls in its worker
  (capabilities, sessions, tokens). The capabilities adoption workaround and the
  per-call pickling of adapters go away. State dies with the worker; durable
  state stays in the external service or, later, the host-service store
  (Decision 6).
- **Concurrency:** a worker answers calls on a small pool whose size the kind
  sets (indexer 4, download client 4, metadata 4, notifier 2, media server 1).
  The process-wide cap on concurrent indexer calls (ADR-0044's eight slots)
  stays a host policy over workers.
- **Isolation:** a worker crash, leak or stall touches only its instance.
  Isolation is availability, not security: plugins stay fully trusted code
  (ADR-0018 Decision 4), with the same filesystem and network access as the
  host user.
- **Resource cost:** one process per enabled instance. The deployment this was
  sized for has about 40
  enabled instances (36 indexers). Forkserver children share the preloaded
  pages, so phase 2 measures proportional memory (PSS), not RSS, which would
  count shared pages once per worker. If the cost is too high, the supervisor
  may instead pool idle instances of one plugin ID into one worker. Phase 2
  measures before choosing; the failure rules below hold either
  way, because recycling acts on the worker.

## Decision 3: failure rules

- **Deadline.** Every call carries one: the caller's budget (search 30 s, feed
  30 s, compat queue 4 s), otherwise the kind's default (metadata 30 s,
  notification 30 s, probe 15 s, snapshot 120 s, activation 15 s). The caller
  gets `TimeoutError` at the deadline, whatever the worker does. Python cannot
  stop the plugin's thread, so the call stays charged to the worker.
- **Recycle.** A worker whose pool is full of calls past their deadlines, or
  with any call past deadline plus 10 s of grace, is terminated, killed after a
  0.25 s join, and restarted. Its other in-flight calls fail as unavailable
  ("plugin restarted"). No caller waits on a recycle. Consecutive recycles
  count toward the same back-off and health warning as crashes, so a plugin
  that stalls on every call is not restarted in a tight loop.
- **Crash.** A worker that exits fails its in-flight calls as unavailable, and
  the supervisor restarts it on the next call, with exponential back-off from
  1 s to 5 min after consecutive crashes or recycles (one counter; a call that
  answers in time resets it). Repeated crashes are a plugins health
  warning naming the instance (ADR-0049), as indexer failures are back-off
  (ADR-0059).
- **Late result.** An answer whose call has expired is dropped by the host,
  logged once at debug, except where the caller registered `on_late` (a late
  download handle is still evidence, ADR-0044). A worker never dies from an
  answer nobody reads: the pipe stays open for the worker's life. Until phase 2,
  a spawned child that finds its parent gone drops the result without a
  traceback.
- **Invalid or oversized result.** A result that cannot be decoded, is not the
  declared type, or exceeds 16 MiB fails the call as a plugin error. It does not
  recycle the worker.
- **Shutdown.** The supervisor stops accepting calls, revokes `on_late`
  callbacks before storage closes, gives workers 2 s to finish, then terminates
  and kills them. Shutdown never waits on plugin code without a bound.

## Decision 4: tests swap the channel, not the services

`PluginChannel` is a typed parameter of the plugin lifecycle, reached through
`create_app(plugins=HostPlugins(..., channel=...))`, per the
[test seams](../development.md#test-seams) rule. Production uses the
process channel; tests pass an in-process channel that runs adapters on the
calling thread (fast, deterministic), or a scripted channel that answers,
times out, crashes or returns late on command. The remaining
`monkeypatch.setattr` patches of `IndexerService.search_with_timeout`,
`download_status_with_timeout` and `PipelineIndexer.search` become
channel fakes. A conformance suite runs every built-in adapter and the external
fake through the process channel, covering stalled I/O, worker exit, state across
calls, oversized/invalid results and shutdown (R03 verification).

## Decision 5: contract and versioning consequences

> Amended by [ADR-0082](0082-managed-plugins.md): the host accepts the current
> contract version and the one before it.

- Plugin contracts stay synchronous typed protocols in `solarr_plugin_api`
  (ADR-0018 Decision 2). Arguments and results cross a process boundary, so
  every contract value must be picklable; the frozen dataclasses already are.
  The conformance suite enforces it for each adapter.
- `DeadlineAwareIndexer.search_with_timeout` and
  `DeadlineAwareDownloadClient.add_with_timeout` stop being preconditions for
  automatic work: the host enforces deadlines itself, so every adapter is
  eligible. The `timeout` they receive stays an advisory budget; built-ins keep
  honoring it so a call ends cleanly rather than by recycle. Each kind's
  contract version stays 1 while `solarr_plugin_api` is unpublished
  (as ADR-0021 Decision 1 kept it: no external consumer has seen it): the deprecated
  deadline-aware
  protocols are removed in the phase 2 slice or a later one without a version
  bump. Once the package is published, removing a protocol needs a contract
  version bump.
- An adapter object no longer needs to be picklable (only its configuration
  and call values do): it is built inside its worker.
- Host-service access (Decision 6) is additive: a host-service API version,
  separate from each kind's contract version, is declared in the manifest by
  plugins that use it.

## Decision 6 (sketch): host services plugins may call

A worker reaches the host through the reverse direction of its channel. Each
host service is a typed request/answer pair defined in `solarr_plugin_api`.
Requests and answers cross as those frozen contract values, decoded and
type-checked by the host into the declared request type before any host
module sees them; the host never unpickles an arbitrary object graph from a
worker into its own code paths. Each pair is
answered by a host module, bounded by a deadline, and granted only when the
manifest declares it (`host:library.read`). Candidate services, each specified
only with its first concrete plugin:

- `library.find` — titles and items by identifier or path (read-only values);
- `parse` — the parser's interpretation of a release title;
- `state` — a small instance-scoped key/value store (JSON values, size-capped),
  the "queryable plugin-owned state" ADR-0018 deferred, without tables;
- `health.report` — a plugin-stated warning shown by health checks;
- `commands.request` — ask the host to run an existing operation (search a
  title, refresh a title), queued through the same job and operation guarantees
  as the native API.

Never offered: ORM sessions, SQL, routes, scheduler threads, other instances'
secrets.

## Decision 7 (sketch): lifecycle hooks

Two shapes, each designed with its first use case:

- **Observers** receive host events after commit: title added, release
  grabbed, download imported, file deleted or replaced, health changed. They
  cannot veto. Delivery is queued per worker with a deadline and drops on
  overflow with a health warning. The notifier kind is the existing observer
  and becomes one consumer of this hook.
- **Advisors** answer a synchronous question inside a decision, such as a
  release score or rejection. They have a short deadline and fail open: a late,
  crashed or invalid advisor has no opinion, and the decision says so. They
  never hold a lock or a transaction.

## Alternatives considered

1. **Keep per-call spawn and extend it to every kind.** It already contains
   stalls, but costs ~120 ms and an interpreter per call, loses adapter state
   between calls (hence the capabilities workaround), forces every adapter to
   be picklable, and cannot carry host-service calls or hooks.
2. **Threads with abandonment** (`_bounded_call`, health checks). This bounds
   the caller's wait but not the resource: a stalled thread is never
   reclaimed, and a stall inside a held lock (activation) is not bounded at all.
3. **One worker per plugin ID** hosting all its instances. Fewer processes, but
   recycling one stalled instance takes down its siblings, for example every
   Torznab indexer at once. Kept only as the idle-pooling optimization in
   Decision 2, subject to phase 2 measurement.
4. **Subinterpreters** (`InterpreterPoolExecutor`). Cheaper than processes, but
   a stalled call cannot be killed either, and C extensions in plugin
   dependencies may not support them.
5. **An async plugin contract.** It fixes nothing a blocking or CPU-bound
   plugin does, and it would rewrite every contract.
6. **A container or OS sandbox per plugin.** It answers security, which is not
   the goal (ADR-0018 keeps plugins trusted), and adds deployment machinery
   a shared seedbox host cannot run.

## Consequences

- Phase 2 (never stall) adds the channel, supervisor and worker. It moves
  every in-process call in the inventory behind them and removes the activation
  call from the write lock. The reproduction tests are rewritten against the
  scripted or process channel, because their fakes close over a
  `threading.Event` that cannot cross a forkserver; they then pass without
  `xfail` markers. Removing the markers alone is not acceptance. Phase 2 also
  replaces the earlier patches.
- Phase 3 specifies Decisions 6 and 7 one service or hook at a time, each with
  its first plugin.
- The host gains a process supervisor to operate and observe, and worker
  processes appear in the diagnostics page and the process list.
- Plugin authors get a stated guarantee: a deadline per call, state kept across
  calls within a worker, a restart on stall or crash, and no host lock held
  while their code runs.

## Phase 2 implementation refinement — 2026-10-25

Installed entry-point discovery also runs outside the host: a disposable
interpreter imports and validates each definition with a 15-second deadline.
Only the manifest JSON and an importable factory reference return; successful
inspection is cached for the process lifetime. Explicit candidate collections
remain the existing in-process discovery seam for controlled tests/embedders.
Production `HostPlugins` discovers installed distributions through the bounded
path. An unavailable definition is a discovery diagnostic, not a startup crash.

The Linux forkserver preloads **only host runtime and contract code**, never
plugin modules. This replaces Decision 2's plugin-preload/fallback scheme:
plugin imports happen inside the individual worker's activation deadline, so a
stalled import cannot poison the shared forkserver. Other platforms use spawn.

Host-to-worker arguments are pickled contract values. Replies use size-limited
JSON envelopes and host-owned Pydantic codecs for each declared result type;
the host does not unpickle plugin-returned objects. Adapter objects themselves
never leave their worker. Optional deadline-aware protocols remain advisory
optimizations for existing adapters; every synchronous adapter is eligible.

Compatibility saves prepare a worker before the compound host write and adopt
it while committing the plugin instance/resource. Update checks the original
resource and instance before adoption. Native saves compare lifecycle versions;
a concurrent save/delete wins over an older pending activation. Unadopted
workers are released. Starting workers remain unknown in health and do not
create indexer failure history. Consecutive worker failures are included in the
plugins health warning using the configured instance name.

### Memory decision

A local Linux/Python 3.14 measurement of forty Torznab instances used **685.18
MiB total worker PSS idle**, and **709.76 MiB** after each answered a simple
`minimum_seeders` call (17.66–17.97 MiB per worker). Sequential activation took
2.46 seconds. These numbers exclude the host/forkserver and do not model large
search results or a real library; they are not production measurements.

Keep one worker per instance for this phase. Sharing idle instances would
couple their crash/recycle behavior and complicate late-result ownership; the
measured ~0.7 GiB budget for forty workers is explicit deployment capacity to
verify before rollout. Revisit pooling only when measured deployment memory
pressure warrants that tradeoff. No deployment is part of this implementation.

## Amendment — 2026-11-28: built-ins run on host threads

The workers were measured on the deployment this was sized for: forty at
~58 MiB PSS each, 2.2–2.45 GiB against the ~0.7 GiB budget above.
Every one was a built-in. Decision 2 now holds for every plugin but the
built-in adapters in `solarr.builtins`, which run on host threads behind the
same channel (Decision 1):

- **Channel.** `HostPluginChannel` routes each activation by its factory:
  a built-in to `ThreadPluginChannel`, anything else to
  `ProcessPluginChannel`, which it creates on the first such activation. A
  host with only built-ins starts no forkserver and no worker.
- **Discovery.** A built-in entry point is imported in the host, as the rest
  of Solarr is, instead of in a disposable interpreter (refinement above).
  A built-in that cannot import is a broken host, not a broken plugin. An
  entry point is a built-in when its module is under `solarr.` and it comes
  from the `solarr` distribution. The channel routes on what discovery
  returned: a factory the host imported from `solarr.builtins` runs on host
  threads, while the reference an inspection returns always gets a worker.
  The webhook notifier keeps a worker too: it speaks Sonarr's and Radarr's
  payloads, so it lives in `compat`, and the architecture rules keep `compat`
  and `builtins` from importing each other, so it cannot share the deadline
  transport below.
- **Deadlines.** Decision 3's caller deadline holds unchanged: each call runs
  on its own thread under the plugin contract's `call_deadline(budget)`, and
  the caller gets `TimeoutError` at the deadline whatever the adapter does.
  Built-ins stop there too: every request goes through `builtins/_http.py`,
  which reads `deadline_remaining()` and shuts its socket at the deadline,
  and a deadline an adapter sets for itself never outlasts the caller's. The
  metadata providers, which used plain `urlopen` with a per-read timeout, now
  use the same openers. `call_deadline` and `deadline_remaining` are additions
  to `solarr_plugin_api` (Decision 5: no contract version change); an
  out-of-tree adapter may read the deadline too. A name lookup, which socket timeouts do not cover, runs on its
  own daemon thread that the caller waits on only until the deadline. One
  lookup per host and port is in flight at a time, and at most eight at once;
  a lookup past the eighth waits for a slot within its caller's deadline.
- **What is given up.** A host thread cannot be killed, so there is no
  recycle: a built-in call that outlives its deadline plus grace counts as a
  failure toward the plugins health warning, as a recycle did, and is left to
  finish. Only a lookup the system resolver never answers can hold a thread
  that long, and it holds a lookup thread, not the caller's. A host that
  never resolves holds one thread however often it is asked for, so other
  hosts keep resolving; only eight such hosts at once make further lookups
  time out until the resolver gives up. A built-in has no other blocking call,
  and one that added one would have to bound it the same way. Parsing an
  answer now shares the host's interpreter lock with the API; that contention
  was not measured (the flow benchmarks did not change).
- **Unchanged.** Results are still checked against their declared types and
  size, errors reach callers as a worker's would (`ConfigurationError` for an
  activation's `ValueError`, `ActivationError` naming the error otherwise),
  pools keep their sizes per kind, late answers still reach `on_late`, and
  an out-of-tree plugin keeps every rule above.

Measured locally (Linux, Python 3.14) with forty saved Torznab instances, a
restart until every instance was active took 5.3–5.5 s before and 0.25–0.35 s
after; the host plus its children held 2,671 MiB PSS before (42 processes)
and 114–122 MiB after (none). That deployment's own figure is checked
at its next update.

## Amendment — 2026-12-27: a connection's own timeout can raise its limits

Issue [#72](https://github.com/solarr-app/solarr/issues/72). An indexer behind a
challenge solver can need more than 30 seconds for its first answer; the solver
alone may take 60. Decision 3's limits cut it off whatever its settings said.

- **Limits.** In a search and a feed read, an indexer's limit is the longer of
  30 s and its own timeout. In a probe (a settings *Test* and the health check),
  it is the longer of 15 s and its own timeout. A shorter timeout changes no
  limit, and every other connection keeps Decision 3's.
- **Maximum.** The host raises a limit to at most 90 s (`ChannelLimits.answer`),
  whatever the setting says. Newznab and Torznab accept up to 90; their default
  stays 10.
- **How the host learns it.** The plugin marks the field:
  `ConfigField("timeout", ..., answer_timeout=True)`. The host reads the stored
  value itself, so it needs no call to the plugin, and a candidate's *Test* works
  before anything is saved. An addition to `ConfigField`, so the contract version
  stays 1. A value that is no positive number raises nothing.
- **Unchanged.** A search still ends at its five-minute deadline (ADR-0044) and
  waits for every indexer before it chooses. A timeout caused by that deadline
  is not the indexer's failure (ADR-0059). The first structured search still
  gives the capabilities read at most half the limit.

Rejected:

- Reading any field named `timeout`. A plugin may count in another unit, and the
  host would be guessing at a name.
- An optional adapter method, as `SeedingIndexer` is. It costs a plugin call
  before every bounded call, and that call can itself wait or fail.
- One higher limit for every indexer. An indexer that is down would then hold a
  search and one of the eight call slots three times as long.

Consequences, all only where a timeout was raised:

- An indexer can hold a call slot for 90 s. Nineteen such indexers take three
  waves, 270 s, which is still inside the search deadline; several such searches
  at once may reach it.
- A cancelled search, and a host that is stopping, wait for a running call to
  end, so up to 90 s. A service manager usually kills the host before that, and
  the search is marked interrupted at the next start, as with 30 s.
- A health run takes longer, and holds the general job lane while it does.

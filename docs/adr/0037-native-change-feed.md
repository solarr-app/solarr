# ADR-0037: the host pushes what went stale, not what changed, over server-sent events

- Status: accepted
- Date: 2026-08-24
- Scope: `ChangeFeed`, `EventBus`, `LibraryDetailService`, `TargetRemovalService`,
  `ItemFileService`, `AcquisitionService`, native `GET /api/v1/events`, the web
  client's query cache
- Builds on: ADR-0030 (FastAPI is the only server; the session is an HttpOnly
  cookie; OpenAPI is the frontend contract), ADR-0022 (the durable queue and its
  append-only history), ADR-0026 (host-owned target facts), ADR-0035 (the daily
  actions that move all of it)

Amended 2026-10-11 by [ADR-0063](0063-background-activity-notices.md): the
`activity` scope nudges the recent-activity read, which has its own resumable
cursor. Notices still carry no rows; Decisions 2 and 5 stand for the feed.

## Context

Every native read the web client performs is a cached answer to a question the
reader asked once. Nothing told it when that answer stopped being true. The
queue was marked never-fresh, which only meant it refetched when a component
remounted or the window regained focus; the operational home and the target
detail did not even do that. A person who started a download and watched the
queue saw a still image.

That is not a cosmetic gap. The queue is the screen the ecosystem's users watch,
and both tools Solarr replaces push to it — Sonarr and Radarr over SignalR. A
first dogfooding session against a UI that only moves when you click reads as a
broken host rather than as a missing feature.

The compatibility surface already carries a SignalR namespace, but it exists to
satisfy ecosystem clients (ADR-0030 Decision 2 keeps compatibility transports
inside this host and unchanged). Building the native client's liveness on it
would mean the native UI depends on an upstream protocol Solarr reproduces for
other people's tools.

## Decision

1. **Server-sent events, not WebSocket and not SignalR.** The traffic is
   one-way: the host tells the browser something changed, and the browser
   answers with ordinary requests it already makes. SSE is that shape exactly.
   It is HTTP, so it carries the existing HttpOnly session cookie with no second
   authentication path, passes through reverse proxies that have no WebSocket
   configuration, and reconnects natively in every client that reads it. A
   WebSocket would buy bidirectionality nothing here wants and cost a second
   transport to authenticate, proxy and keep alive. SignalR stays what ADR-0030
   made it: a compatibility surface for other people's tools, never the native
   client's dependency.
2. **A notice names a scope, never a payload.** `GET /api/v1/events` streams
   `{seq, scope, owner, key}` and nothing else. A feed carrying the changed row
   would be a second source of truth for a document the client pages, filters
   and sorts through a read model it does not own — and the two accounts would
   disagree the first time either side changed. Told only that a read is stale,
   the client refetches through the same operation it already uses, and the host
   stays the one account of every document.
3. **The scopes are the client's cache vocabulary, not the host's tables.**
   `queue`, `history`, `overview`, `library`, `calendar`, `target` are the query
   key roots the web client already invalidates after its own mutations, so a
   notice is applied without interpretation. Naming a table instead would put a
   translation table in the browser, and a translation table is the thing that
   rots when a read model grows a join. A scope the client does not recognise is
   ignored, so the host can add one without breaking a stale bundle.
4. **The feed is a subscriber of the existing domain event bus.** Services
   already announce what they did; `publish_changes` is the single place that
   says which reads each fact invalidates. Making every service publish twice —
   once as a domain event, once as a cache notice — is how the two accounts
   drift apart. The bus gained the facts it was missing (`AcquisitionUpdated`,
   `AcquisitionRemoved`, `TargetRemoved`, `TargetMonitoringChanged`,
   `ItemFileChanged`) rather than the feed gaining a private publication path.
   Nothing in the mapping reads a media kind: a target is an opaque owner and
   key, as it is everywhere else in core.
5. **A slow reader loses notices; it never blocks a write.** Each subscriber
   holds a bounded buffer that drops its oldest entries when it falls behind, and
   publication is safe from the coordinator's thread. Dropping is harmless
   precisely because of Decision 2: every notice is an instruction to refetch in
   full, so a reader that missed some recovers completely on the next one it
   sees. `seq` is a diagnostic, not a cursor — there is no history to resume
   from, and offering one would invite a client to reconstruct state it should
   be asking for.
6. **Polling stays, as the floor rather than the mechanism.** The queue refetches
   every 5s, the home every 15s, and a target detail every 15s only while it has
   an acquisition in flight — never while the tab is in the background. It is
   cheap, it is what keeps a host behind a buffering proxy usable, and it is the
   reason a dropped stream degrades to a slower UI instead of a dead one.
7. **One subscription for the application, mounted by the root shell.** A
   per-page subscription would open and tear down a stream on every navigation
   and lose the notices that arrive in between. The shell renders the connection
   state as a status pill — and shows nothing at all while the stream is merely
   young, because "connecting" is also what a healthy stream with nothing to say
   looks like.

## Consequences

- The native surface gains one operation, `readChangeFeed`, declared in OpenAPI
  as a stream of `ChangeEventResponse`. The generated TypeScript client produces
  a real SSE operation for it, so the browser's only live connection is described
  by the same contract as every other read (ADR-0030 Decision 3) and the endpoint
  string is not written by hand anywhere.
- FastAPI's own SSE transport owns the framing, the 15-second idle keepalive
  comment and the no-buffering headers. The host writes a generator of the event
  model, not a wire format.
- The web client gains `frontend/src/api/live.ts`: one module that maps a scope
  to a query key, coalesces a burst into one invalidation per read, and reports
  connection state. It is the only place in the client that acts on the cache
  without a reader having asked it to.
- Notices published while nobody is attached are gone, not queued. Reconnecting
  resumes future notices without replaying missed events. Since then
  (2026-11-28) the client then asks the reads on screen again once (every
  query but background activity, which catches up from its cursor, and the
  session, read again when the stream dropped), so an open page does not keep
  what it read before the gap. See the [proxy operating limits](../proxy-streaming.md).
- The host ends every open stream as it shuts down (2026-12-01).
  uvicorn waits for open connections before the application's shutdown, so
  an open page held a stop until the service manager killed the process, and
  the host's services never stopped. `solarr serve` runs a `HostServer` that
  closes the feed first; each stream then finishes as an ordinary response,
  and the client reconnects to whichever host answers next, as after any
  dropped stream. Any other long-lived response must end itself the same
  way. What a stop still finds open after 10 s (a client that stopped
  reading, a slow upstream fetch) is cancelled, under the 15 s a service
  manager allows, so the host's shutdown runs either way.
- The feed is per-host-process. A second Solarr process over the same database
  (ADR-0022 Decision 4 allows one) does not see the first one's writes. That is
  the polling floor's other job, and a cross-process feed is not worth a message
  bus dependency at this scale.
- Not decided here: per-reader filtering. Every attached client is told about
  every scope, including targets it is not looking at. The notices are four
  small fields and the client discards what it has nothing cached for; narrowing
  the stream would mean the host tracking what each browser is showing, which is
  state the host has no reason to hold.

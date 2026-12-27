# ADR-0086: compress assets while building and other answers as they leave

- Status: accepted
- Date: 2026-12-27
- Scope: `solarr.compression`, the wheel's `assets/`, every HTTP response
- Builds on: [ADR-0030](0030-frontend-build-and-runtime-boundary.md) (FastAPI is the only
  server), [ADR-0033](0033-web-client-is-a-distribution-build-artifact.md) (the wheel build
  makes the client), [ADR-0037](0037-native-change-feed.md) (live updates are a stream)

## Context

The host sent everything uncompressed: 1.35 MB for the main script, and several megabytes
for a compatibility client that lists a large library. Nothing recorded a reason. Sonarr
and Radarr both compress, with Brotli first.

## Decision

1. **Files under `/assets` are compressed once, while the client is built.** A Vite plugin
   writes a `.br` and a `.gz` copy beside each, at the highest level. Both are needed:
   browsers offer Brotli only over HTTPS and on localhost. The host sends the copy the
   client prefers and otherwise the plain file. Each copy has its own ETag, length and
   ranges. `index.html` has no copy, because the wheel build rewrites it afterwards.
2. **A build without the copies fails.** The host would serve the plain files and nothing
   would look wrong, so `tools/check_frontend_artifact.py` requires them, in the checks
   before a push and in the wheel build.
3. **Everything else goes through Starlette's gzip responders** at level 5, from 1 KiB up.
   Level 9 takes over twice as long for a few percent. Python has no Brotli in its standard
   library, and gzip does not justify a dependency. Large bodies are compressed off the
   event loop.
4. **The headers stay true.** `Vary` names `Accept-Encoding` once, also on a 304. A body
   compressed as it leaves gets a weak ETag and offers no ranges, because both would
   describe other bytes. `gzip;q=0` is a refusal. A client that accepts no compression
   gets the same bytes as before; only `Vary` is new on native answers. A HEAD outside
   `/assets` describes the uncompressed body, without `Vary`: there is no body to decide on,
   and RFC 9110 section 9.3.2 allows leaving such headers out.
5. **The change feed is never compressed.** A compressor may hold a notice back.
   `text/event-stream` is excluded, and tests hold a stream open to prove it.
6. **Compatibility failures are never compressed and carry no `Vary`.** Upstream's
   `Startup.cs` (Sonarr and Radarr, `develop`) registers `UseExceptionHandler` before
   `UseResponseCompression`, so its error answers bypass compression, as the captured ones
   show. Successful answers are compressed there and here. The coding differs: gzip where
   upstream prefers Brotli, which a client negotiates either way.

## Why BREACH does not apply

BREACH recovers a secret from the size of compressed responses. It needs all of: a secret
in a response, text the attacker chose in the same response, many requests made with the
victim's credentials, and a view of the encrypted traffic.

- **No answer a cookie can fetch mixes the two.** Those that hold a secret in clear are
  `GET /api/v1/settings/api-key`, which is also under the minimum size and so not compressed,
  and the plugin reads such as `GET /api/v1/notifiers`: declared secrets are masked, but an
  address can carry a token too. None echoes anything from its request.
  There is no CSRF token to recover: writes check `Origin`, and a foreign one gets 403.
- **Compatibility answers need the API key.** Indexer answers there return the indexer's key
  in clear, as upstream's do, and a write returns what was submitted. These routes never
  accept the cookie, so whoever can make the request already holds the host's key.
- **Another site cannot make the requests.** The session cookie is `SameSite=Strict`, and
  the API key travels in a header or query the attacker would have to know already.
  `SameSite` compares sites, not origins, so a page on a sibling subdomain, or another
  port of the same host, can still cause reads that carry the cookie. For that case the
  first point is what protects.

So a GET that accepts the session cookie must not answer a stored secret together with
request input. One that has to must send `Content-Encoding: identity`, which leaves it
uncompressed.

## Rejected

- **Compress at the reverse proxy only.** Most installs have none.
- **Compress assets on each request.** Brotli at its best level takes seconds for the main
  script, and the result never changes.
- **A Brotli dependency for other answers.** It adds a compiled package for a modest gain over
  gzip on JSON.

# ADR-0038: the host fetches, caches and serves cover art; the browser only ever loads same-origin images

- Status: accepted
- Date: 2026-08-24
- Scope: `solarr.artwork`, `TargetMetadataStore`, `LibraryReadModel`, native
  `GET /api/v1/metadata/{namespace}/{id}/poster` and
  `GET /api/v1/library/{owner}/{key}/poster`, the web client's `Poster` primitive
- Builds on: ADR-0034 (metadata search is a provider capability; a candidate
  carries the provider's own remote poster URL), ADR-0030 (FastAPI is the only
  server, OpenAPI is the frontend contract), ADR-0031 (semantic tokens and
  owned primitives)

## Context

ADR-0034 shipped the unified add screen and deliberately left it text-only. A
`MetadataCandidate` carries the provider's own poster URL, and rendering it
would have had the reader's browser open a connection to `image.tmdb.org` — so
the choice was made on title, year, kind, overview and identifier, all of which
come from this host. That paragraph named artwork as the one thing not decided,
and left it to the configuration slice.

The gap is not cosmetic. A poster is how a person finds a title in a library of
five hundred: recognition is instant and reading five hundred titles is not.
Phase 3 exit requires that a maintainer dogfooding Solarr does not reach for
Sonarr or Radarr's UI, and both of those are built around cover art. A
text-only library is the most visible remaining reason to switch back.

Three things make the naive fix wrong. A browser reaching a provider CDN
directly leaks every reader's IP address, user agent and browsing pattern to a
third party the operator configured for *metadata*, not for tracking. It
requires a content policy that permits arbitrary third-party image hosts, which
is the policy an XSS wants. And it silently breaks the common deployment where
the server has outbound internet access and the laptop looking at it does not —
a NAS behind a VPN shows every poster as a broken image.

## Decision

1. **The host fetches artwork and serves it from its own origin.** Every image
   a Solarr page shows is a native route on this host. The browser never learns
   a provider's address, no content policy has to allow a third-party image
   host, and a deployment whose server can reach TMDB serves artwork to a client
   that cannot.
2. **Only a URL a configured metadata provider vended is ever fetched.** No
   route accepts a URL. The two routes address artwork by an identity the host
   already holds — a metadata identifier, or a library target — and resolve that
   through the configured providers or through the metadata document the add
   recorded. A caller-supplied URL would make this host a request forwarder for
   anything reachable from inside the network it runs in, which is server-side
   request forgery with a cache attached. The fetch is further bounded: https
   only, ten seconds, five mebibytes, one in-flight fetch per URL, and a content
   type on the `image/jpeg | image/png | image/webp` allowlist, so what leaves
   this host through an `<img>` cannot be a document the browser executes.
3. **The browser is told whether artwork exists, never where it lives.** A
   library row, a target document and a search candidate each carry a `poster`
   boolean. `MetadataCandidateResponse` no longer carries `poster_url` at all:
   a field the browser must not act on has no business being on the document it
   reads. The plugin contract keeps `MetadataCandidate.poster_url`, because that
   is how a provider tells this host where the image is.
4. **The disk cache is content-addressed by the sha256 of the source URL**,
   stored under the host's data directory beside the library database. That is
   what makes serving the bytes immutably honest: a provider that re-arts a
   title vends a different URL, and a different URL is a different cache entry
   rather than a stale one. The digest is the served `ETag`, so a repeat request
   is a 304. A target's poster is `max-age=31536000, immutable`; a candidate's
   is one day, because the identifier outlives the artwork behind it.
5. **Posters only, for now.** Fanart, banners and per-item stills are the same
   mechanism with a different image kind, and adding them is a route and a
   selector rather than a design. Posters are what the three surfaces that exist
   today — the combined library, the add screen, the target header — actually
   render.

## Consequences

- One new host-owned piece of state: a directory of cached images. It is
  derived, so deleting it costs a re-fetch and nothing else, and it is not in
  SQLite — a five-mebibyte blob per target would bloat every backup, every
  `VACUUM` and every read of a database whose rows are otherwise small.
- `TargetMetadataStore` answers `poster_urls()` in one read, because the
  combined library states artwork per row and a query per row is the difference
  between one read and five hundred.
- The add screen's thumbnails are answered from the candidates the reader's own
  search returned, remembered in a bounded in-memory directory. An identifier
  that has been evicted, or one reached without a prior search, falls back to a
  provider `lookup`. Artwork therefore never *requires* a search to have
  happened, and a page of twenty results never triggers twenty lookups.
- The built-in TVDB provider now carries the series artwork its extended lookup
  already returned. Without it a series added through discovery would have been
  recorded with no images and shown no poster.
- Two native operations answer bytes rather than a document. They are declared
  in OpenAPI as `image/*` and named explicitly in `tests/test_native_contract.py`
  as the whole of the exemption from the named-component rule, so the contract
  stays honest rather than quietly growing untyped responses.
- A plugin that vends artwork over plain HTTP gets no poster rather than a
  downgraded page. This is worth restating in the plugin contract when it
  freezes at Phase 4.

## Rejected

**Let the browser load the provider CDN directly.** One line of frontend code
and no host state. Rejected on three counts, each sufficient: it discloses every
reader to a third party chosen for a different purpose; it demands a content
policy permissive enough to make XSS materially worse; and it breaks the
server-online/client-offline deployment that a self-hosted media manager is
frequently in. It also makes offline behaviour incoherent — half a page loads.

**A general URL proxy, `GET /api/v1/artwork?url=…`.** Trivially general, and
trivially an SSRF primitive: an authenticated reader could aim this host at
`http://169.254.169.254/`, at an internal admin panel, or at any host on the
network the container sits in, and read the answer. Constraining it with an
allowlist of provider hostnames would only re-derive decision 2 by a longer and
more fragile route, since the allowlist has to be kept in step with what the
configured providers actually use.

**Store artwork in SQLite.** It would make the cache transactional with the
metadata it belongs to and remove a directory to manage. Rejected because image
bytes are the one thing this database is worst at holding: they would dominate
every backup and every page-cache decision, and they are entirely reconstructible
from the provider, which is the definition of what does not belong in the durable
record.

**Fetch artwork eagerly at add time.** It would make a poster's first render
instant. Rejected because it moves an unbounded network fetch into the write
path of an add that is otherwise one transaction, and it fetches artwork for
every target in a bulk import whether or not anyone ever looks at it.

## Amendment (2026-11-28): failed fetches are remembered

A failed fetch was forgotten at once, so while a provider's image host was
down every poster request waited out the 10 s timeout again, each holding a
worker thread (FastAPI's pool is 40) and, over HTTP/1.1, one of the tab's six
connections; a page's own API reads queued behind its posters. The cache now
has a failed state, held for 60 s (`ARTWORK_RETRY_SECONDS`) and answered as
the same 502 without a fetch:

- No answer from the image host (`ArtworkSourceDown`: no connection, a DNS
  failure, a timeout, a reset or broken reply, TLS, a 5xx, 408 or 429) fails
  every URL on that host at once for the minute, with a message that names
  the host rather than another URL.
- A 4xx, a URL the transport cannot send, or an answer that is not a storable
  image fails that URL alone.
- After the minute one request tries again while the others keep failing for
  up to its 10 s; its outcome decides. Any successful fetch from the host
  clears the host's failure.

Failures are kept in memory only, so a restart asks again.

## Amendment (2026-12-01): a few fetches per image host

The failure memory above left the first wave of an outage: each poster in flight waited
out
the timeout on one of FastAPI's 40 workers and one of the tab's six HTTP/1.1
connections, so a page's own reads queued behind its posters. The poster
routes are now `async` and await `ArtworkService.serve`:

- Fetches run on eight threads of their own (`ARTWORK_THREADS`) and cached
  art is read on four more (`ARTWORK_READ_THREADS`), never the pool the
  host's API reads use, so a poster already on disk never waits behind a
  host that does not answer.
- An image host has at most three fetches in flight
  (`ARTWORK_HOST_FETCHES`); the other requests wait on the event loop,
  holding no thread.
- A waiting request fails at once with a 502 saying the host is not
  answering yet once its host has neither finished a fetch nor been sent a
  new one for 3 s (`ARTWORK_STALL_SECONDS`). It is not remembered as a
  failure: the fetches in flight decide that. A host that keeps answering
  keeps its queue moving, one slow image included, however many posters a
  cold cache asks for.
- Art already known to fail is refused before it waits for a slot.

Resolving which image to show (a local poster, the stored document, or a
provider lookup for a candidate) still runs in the worker pool.

What this bounds is the host's side. In the browser, over HTTP/1.1, the
three fetches of a host that went down still hold three of the tab's six
connections until their timeout, and the requests waiting behind them up to
3 s; two hosts down at once can still fill all six for the timeout. Behind a
reverse proxy that speaks HTTP/2 to the browser, posters share one
connection with the page's reads and do not hold them up; which protocol a
deployment's proxy speaks is not checked here.

The stall assumes a host that answers does so within 3 s. A host slow on
every image (original-size posters on a saturated link) fails a cold page's
waiting posters; the 502 is not remembered, so the next load asks again.

## Amendment (2026-12-30): backdrops, and trailers on a click

Requesters browse titles by their art (ADR-0094), so their area also serves
wide backdrops, at
`GET /api/v1/requests/titles/{kind}/{namespace}/{value}/backdrop`. Decision 5
is widened to that and no further: no other page asks for one.

- Everything above holds for them: the host fetches, the browser is told
  `has_backdrop` and never an address, and the same limits apply, 5 MiB
  included. The TMDB plugin therefore asks for its 1280-pixel size, not the
  original.
- They share the 256 MB of disk that holds the requesters' posters, apart from
  the library's artwork.

A trailer is the one thing a page loads from another site. The content policy
gains `frame-src https://www.youtube-nocookie.com` and nothing else; images,
scripts and connections stay same-origin. The conditions:

- Nothing is asked of YouTube until the reader presses *Play trailer*, beside a
  sentence that says where the video comes from. Only then is the frame made,
  and closing the dialog removes it.
- The host passes on a video's id, never an address, and only one of eleven
  letters, digits, `-` or `_`. Any other value is dropped.

## Amendment (2026-12-31): person portraits in the requester area

Requesters can browse cast, crew, authors and narrators on dedicated person
pages, so their area also serves portraits at
`GET /api/v1/requests/people/{namespace}/{value}/image` (`Cache-Control:
private`).

- The browser receives `has_image` booleans and never a source address.
- TMDB asks for bounded sizes (`w185` for cast cards, `w342` for person page
  headers) rather than `/original`.
- Portraits share the same 256 MB requester artwork cache, apart from the
  library's artwork, and are gated behind the same media-kind eligibility check
  as the person endpoint (ADR-0094).

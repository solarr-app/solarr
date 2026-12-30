"""Host-owned cover art: fetched once by this host, cached, served same-origin.

The browser never reaches a metadata provider's CDN. Every image a Solarr page
shows is a native route on this host, so a reader's IP address, user agent and
browsing pattern stay inside the deployment they configured, no content policy
has to allow a third-party image host, and an installation that can reach TMDB
from the server but not from a laptop still shows artwork (ADR-0038).

What keeps this from being an open proxy is that no caller ever names a URL.
The routes address artwork by the identity the host already knows — a metadata
identifier, or a library target — and the URL is whatever a *configured*
metadata provider vended for it. A caller-supplied URL would make this host a
request forwarder for anything reachable from inside the network it runs in.

The cache is content-addressed on the source URL, which is what lets the served
bytes be immutable: a provider that re-arts a title vends a different URL, and a
different URL is a different cache entry rather than a stale one.
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
import os
import ssl
import threading
import time
from collections import OrderedDict
from collections.abc import AsyncGenerator, Callable, Generator, Iterable
from contextlib import asynccontextmanager, contextmanager, suppress
from dataclasses import dataclass, field
from http.client import BadStatusLine, HTTPMessage, IncompleteRead, RemoteDisconnected
from pathlib import Path
from typing import IO, override
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from anyio import CapacityLimiter, to_thread

from solarr.plugins.metadata import MetadataProviderService
from solarr.plugins.registry import ActivationError
from solarr_plugin_api import (
    MetadataCandidate,
    MetadataIdentifier,
    MetadataKind,
    MetadataLookup,
    MetadataResult,
)

__all__ = [
    "ARTWORK_CONTENT_TYPES",
    "ARTWORK_HOST_FETCHES",
    "ARTWORK_RETRY_SECONDS",
    "ARTWORK_STALL_SECONDS",
    "LOCAL_POSTER_NAMES",
    "MAX_ARTWORK_BYTES",
    "Artwork",
    "ArtworkFetchError",
    "ArtworkService",
    "ArtworkSourceDown",
    "LocalPosterIndex",
    "PosterDirectory",
    "fanart_url_of",
    "poster_url_of",
    "urlopen_artwork",
]

logger = logging.getLogger(__name__)

#: The only content types this host will store and serve. An allowlist rather
#: than a denylist: whatever a provider answers with, what leaves here is an
#: image, so a compromised or mistaken provider cannot turn an ``<img>`` into a
#: document the browser executes.
ARTWORK_CONTENT_TYPES = {
    "image/jpeg": ".jpg",
    "image/png": ".png",
    "image/webp": ".webp",
}

#: Ceiling on one stored image. A poster is tens of kilobytes; anything past
#: this is a provider answering with something that is not a poster.
MAX_ARTWORK_BYTES = 5 * 1024 * 1024

#: One fetch's budget. Artwork is decoration on a page the reader already has,
#: so a slow provider must fail rather than hold a worker.
ARTWORK_TIMEOUT_SECONDS = 10.0

#: How long a failed fetch is answered from memory before it is tried again. A page shows its
#: posters at once, and each request for art that
#: just failed would otherwise wait out the timeout again while holding a
#: worker and one of the tab's few connections.
ARTWORK_RETRY_SECONDS = 60.0

#: Fetches one image host may have in flight at once. A page asks for
#: all its posters together; the rest wait their turn on the event loop.
ARTWORK_HOST_FETCHES = 3

#: How long requests waiting for an image host wait on fetches that have not
#: answered. A host that answers does so well within it; past it the host is
#: taken to be down, and the waiting requests fail at once rather than each
#: holding one of the tab's connections for a timeout.
ARTWORK_STALL_SECONDS = 3.0

#: Threads artwork fetches may use at once, apart from the pool the host's API
#: reads run in, so posters never take a worker a page needs.
ARTWORK_THREADS = 8

#: Threads for reading cached art, apart from fetches, so a poster already on
#: disk never waits behind image hosts that do not answer.
ARTWORK_READ_THREADS = 4


class ArtworkFetchError(Exception):
    """Artwork this host was told about but could not obtain."""


class ArtworkSourceDown(ArtworkFetchError):
    """The image host did not answer: a timeout, no connection or a 5xx.

    Every image on that host fails the same way for now, unlike a refusal of
    one URL (a 4xx) or an answer that is not an image.
    """


@dataclass(frozen=True, slots=True)
class Artwork:
    """One image as this host serves it."""

    content_type: str
    body: bytes
    #: The cache address, which is also the served ``ETag``. Derived from the
    #: source URL, so it changes exactly when the provider's artwork does.
    digest: str


#: A fetch of one https URL, answering its content type and bytes. Injected so
#: tests never open a socket and a deployment can substitute its own transport.
#: A transport raises :class:`ArtworkSourceDown` when the image host did not
#: answer, and :class:`ArtworkFetchError` when it refused this one URL.
Fetch = Callable[[str], tuple[str, bytes]]

#: Failures that say the image host did not answer, not that one URL is bad:
#: no connection (``URLError`` wraps DNS and refused connections), a timeout,
#: a reset or a broken reply. A URL the transport cannot even send (a space,
#: a character outside ASCII) is that URL's own failure.
_HOST_FAILURES: tuple[type[BaseException], ...] = (
    URLError,
    TimeoutError,
    ConnectionError,
    ssl.SSLError,
    RemoteDisconnected,
    IncompleteRead,
    BadStatusLine,
)
#: HTTP answers about the image host rather than the URL: a 5xx, a request
#: timeout and a rate limit.
_HOST_STATUSES = frozenset({408, 429})


class _HttpsOnlyRedirectHandler(HTTPRedirectHandler):
    """Refuse artwork redirects that downgrade away from HTTPS."""

    @override
    def redirect_request(
        self,
        req: Request,
        fp: IO[bytes],
        code: int,
        msg: str,
        headers: HTTPMessage,
        newurl: str,
    ) -> Request | None:
        if urlsplit(newurl).scheme.lower() != "https":
            raise ArtworkFetchError("artwork redirect must be https")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


_ARTWORK_OPENER = build_opener(_HttpsOnlyRedirectHandler())


def urlopen_artwork(url: str) -> tuple[str, bytes]:
    """Fetch one image with the standard library, the way the providers do.

    The built-in TMDB and TVDB adapters reach their APIs through ``urlopen``
    (``builtins/_metadata_http.py``); artwork uses the same transport rather
    than adding an HTTP dependency for one route.
    """

    request = Request(url, headers={"Accept": "image/*"})
    try:
        with _ARTWORK_OPENER.open(request, timeout=ARTWORK_TIMEOUT_SECONDS) as response:
            declared: str = response.headers.get_content_type()
            # One byte past the cap is read on purpose: a body that fills the
            # buffer exactly is indistinguishable from one that overruns it.
            body: bytes = response.read(MAX_ARTWORK_BYTES + 1)
    except ArtworkFetchError:
        raise
    except HTTPError as error:
        # A 4xx is about this URL; a 5xx, a request timeout or a rate limit is
        # the image host itself.
        down = error.code >= 500 or error.code in _HOST_STATUSES
        failure = ArtworkSourceDown if down else ArtworkFetchError
        raise failure(f"artwork could not be fetched: {error}") from None
    except _HOST_FAILURES as error:
        raise ArtworkSourceDown(f"artwork could not be fetched: {error}") from None
    except Exception as error:  # noqa: BLE001 -- transport failures are this host's to report
        raise ArtworkFetchError(f"artwork could not be fetched: {error}") from None
    return declared, body


@dataclass(slots=True)
class _HostSlots:
    """One image host's fetches in flight, by when each started."""

    started: dict[object, float] = field(default_factory=dict)
    #: When a fetch from the host last ended, however it ended.
    finished: float = 0.0
    changed: asyncio.Event = field(default_factory=asyncio.Event)


@dataclass(slots=True)
class _LoopState:
    loop: asyncio.AbstractEventLoop
    threads: CapacityLimiter
    reads: CapacityLimiter
    hosts: dict[str, _HostSlots] = field(default_factory=dict)


@dataclass
class _HeldLock:
    lock: threading.Lock
    waiters: int = 0


class ArtworkService:
    """Fetch, cache and serve one provider-vended image.

    Serialized per URL: a library page renders fifty posters at once and a cold
    cache would otherwise open fifty concurrent fetches for the same missing
    image the moment two rows shared one.

    A failure is remembered for :data:`ARTWORK_RETRY_SECONDS`: an
    image host that did not answer fails every URL on it at once, and a URL
    refused, or answered with something that is not an image, fails alone.
    After that one request tries again while the rest keep failing for as
    long as its fetch may take, so a recovering host is not met by every
    waiting request at once; a fetch from the host that succeeds clears it.

    With ``max_bytes`` the cache is kept within that size, the images used
    longest ago going first; without it, everything stays.
    """

    def __init__(
        self,
        root: Path,
        *,
        fetch: Fetch = urlopen_artwork,
        clock: Callable[[], float] = time.monotonic,
        host_fetches: int = ARTWORK_HOST_FETCHES,
        stall_seconds: float = ARTWORK_STALL_SECONDS,
        max_bytes: int | None = None,
    ) -> None:
        self._root = root
        self._max_bytes = max_bytes
        #: Held over a write and the pruning after it, so a pruning sees no
        #: half-written file of this service's own.
        self._disk = threading.Lock()
        self._fetch = fetch
        self._clock = clock
        self._host_fetches = host_fetches
        self._stall_seconds = stall_seconds
        self._guard = threading.Lock()
        self._in_flight: dict[str, _HeldLock] = {}
        #: Image host, or URL digest, to (until, why), while a failure stands.
        #: The third field is the request trying again after the minute, if any.
        self._failed: dict[str, tuple[float, str, object | None]] = {}
        self._loop_state: _LoopState | None = None

    async def serve(self, url: str) -> Artwork:
        """:meth:`get`, for a request: waiting for its image host off any thread.

        Cached art is read at once. A fetch waits for one of the host's
        :data:`ARTWORK_HOST_FETCHES` slots on the event loop; one that would
        queue behind a host that has neither answered nor been asked anything
        for :data:`ARTWORK_STALL_SECONDS` fails now instead, as does one for a
        host or URL already known to fail. Reads and fetches run on threads of
        their own. A slot's time includes any wait for a fetch thread,
        which only runs out when more image hosts than fit in
        :data:`ARTWORK_THREADS` hang at once.

        :raises ArtworkFetchError: as :meth:`get`, or the host is not answering.
        """

        state = self._state()
        found = await to_thread.run_sync(self._ready, url, limiter=state.reads)
        if isinstance(found, Artwork):
            return found
        async with self._slot(state, found):
            return await to_thread.run_sync(self.get, url, limiter=state.threads)

    def _ready(self, url: str) -> Artwork | str:
        """The cached image, or the host to fetch it from if nothing says it fails."""

        _, digest, hostname = self._parsed(url)
        cached = self._cached(digest)
        if cached is not None:
            return cached
        now = self._clock()
        with self._guard:
            for key in ("host:" + hostname, digest):
                failure = self._failed.get(key)
                # Standing, or being tried again by another request within
                # its fetch's time: this one would only fail behind it. Past
                # that, ``get`` decides, as for any request.
                if failure is not None and failure[0] > now:
                    raise ArtworkFetchError(f"{failure[1]} (not asked again yet)")
        return hostname

    def _state(self) -> _LoopState:
        # Event-loop objects belong to the loop that made them; a host has
        # one, and a test may run several in turn.
        loop = asyncio.get_running_loop()
        with self._guard:
            if self._loop_state is None or self._loop_state.loop is not loop:
                self._loop_state = _LoopState(
                    loop, CapacityLimiter(ARTWORK_THREADS), CapacityLimiter(ARTWORK_READ_THREADS)
                )
            return self._loop_state

    @asynccontextmanager
    async def _slot(self, state: _LoopState, hostname: str) -> AsyncGenerator[None]:
        slots = state.hosts.setdefault(hostname, _HostSlots())
        while len(slots.started) >= self._host_fetches:
            # Stalled only while nothing has come back from the host and
            # nothing new was sent to it: one slow image among fetches that
            # keep finishing is a host that answers.
            waited = time.monotonic() - max(slots.finished, *slots.started.values())
            if waited >= self._stall_seconds:
                # Not remembered: nothing was asked of the host, and the
                # fetches in flight decide what it is.
                raise ArtworkFetchError(f"artwork host {hostname} is not answering yet")
            slots.changed.clear()
            with suppress(TimeoutError):
                await asyncio.wait_for(slots.changed.wait(), self._stall_seconds - waited)
        token = object()
        slots.started[token] = time.monotonic()
        try:
            yield
        finally:
            del slots.started[token]
            slots.finished = time.monotonic()
            slots.changed.set()

    def get(self, url: str) -> Artwork:
        """The image at one provider-vended URL, from cache or from its source.

        :raises ArtworkFetchError: the URL is not fetchable, the source refused,
            or what came back is not a storable image.
        """

        cleaned, digest, hostname = self._parsed(url)
        cached = self._cached(digest)
        if cached is not None:
            return cached
        source = "host:" + hostname
        attempt = object()
        self._raise_if_failed(attempt, source, digest)
        with self._lock(digest):
            # Re-checked inside the lock: whoever held it may have been
            # fetching exactly this image, and may have failed.
            cached = self._cached(digest)
            if cached is not None:
                return cached
            self._raise_if_failed(attempt, source, digest)
            try:
                content_type, body = self._fetch(cleaned)
            except ArtworkSourceDown:
                # Said without the URL: the 502 of every other URL on this
                # host carries it.
                self._remember(source, f"artwork host {hostname} did not answer")
                raise
            except ArtworkFetchError as error:
                self._remember(digest, str(error))
                raise
            try:
                artwork = Artwork(self._checked(content_type, body), body, digest)
            except ArtworkFetchError as error:
                self._remember(digest, str(error))
                raise
            self._store(artwork)
            with self._guard:
                self._failed.pop(source, None)
            return artwork

    @staticmethod
    def _parsed(url: str) -> tuple[str, str, str]:
        """The URL as fetched, its cache digest and its host."""

        cleaned = url.strip()
        if not cleaned.lower().startswith("https://"):
            # Plain HTTP would let a provider downgrade the reader's page, and
            # `file:`/`data:` would reach this host's own filesystem.
            raise ArtworkFetchError("artwork URL must be https")
        try:
            hostname = urlsplit(cleaned).hostname or ""
        except ValueError:
            raise ArtworkFetchError("artwork URL is malformed") from None
        return cleaned, hashlib.sha256(cleaned.encode()).hexdigest(), hostname

    def _raise_if_failed(self, attempt: object, *keys: str) -> None:
        now = self._clock()
        with self._guard:
            for key in keys:
                failure = self._failed.get(key)
                if failure is None or failure[2] is attempt:
                    continue
                until, why, _ = failure
                if until > now:
                    raise ArtworkFetchError(f"{why} (not asked again yet)")
                # This request tries again; the others keep failing until its
                # fetch has had its time, and its outcome then decides.
                self._failed[key] = (now + ARTWORK_TIMEOUT_SECONDS, why, attempt)

    def _remember(self, key: str, why: str) -> None:
        now = self._clock()
        with self._guard:
            # Expired entries go as new ones arrive, so the map holds only the
            # failures of the last minute.
            for stale in [name for name, failure in self._failed.items() if failure[0] <= now]:
                del self._failed[stale]
            self._failed[key] = (now + ARTWORK_RETRY_SECONDS, why, None)

    @staticmethod
    def _checked(content_type: str, body: bytes) -> str:
        declared = content_type.split(";", 1)[0].strip().lower()
        if declared not in ARTWORK_CONTENT_TYPES:
            raise ArtworkFetchError(f"artwork content type is not an image: {declared!r}")
        if not body:
            raise ArtworkFetchError("artwork response is empty")
        if len(body) > MAX_ARTWORK_BYTES:
            raise ArtworkFetchError("artwork exceeds the size this host will store")
        return declared

    def _paths(self, digest: str) -> tuple[Path, ...]:
        # The extension carries the content type, so a cache entry is one file
        # rather than a blob and a sidecar that can disagree with it.
        directory = self._root / digest[:2]
        return tuple(directory / f"{digest}{suffix}" for suffix in ARTWORK_CONTENT_TYPES.values())

    def _cached(self, digest: str) -> Artwork | None:
        for content_type, path in zip(ARTWORK_CONTENT_TYPES, self._paths(digest), strict=True):
            try:
                artwork = Artwork(content_type, path.read_bytes(), digest)
            except OSError:
                continue
            if self._max_bytes is not None:
                # The modification time is when it was last used.
                with suppress(OSError):
                    os.utime(path)
            return artwork
        return None

    def _store(self, artwork: Artwork) -> None:
        suffix = ARTWORK_CONTENT_TYPES[artwork.content_type]
        path = self._root / artwork.digest[:2] / f"{artwork.digest}{suffix}"
        path.parent.mkdir(parents=True, exist_ok=True)
        # Written beside the destination and moved into place, so a torn write
        # never becomes a cache hit that serves half an image forever.
        pending = path.with_suffix(f"{suffix}.pending")
        with self._disk:
            pending.write_bytes(artwork.body)
            pending.replace(path)
            if self._max_bytes is not None:
                self._prune(self._max_bytes)

    def _prune(self, limit: int) -> None:
        """Remove what was used longest ago until the cache fits, best effort."""

        try:
            held: list[tuple[int, int, Path]] = []
            for path in self._root.glob("*/*"):
                if path.suffix == ".pending":
                    # Left by a write that never finished.
                    path.unlink()
                    continue
                found = path.stat()
                held.append((found.st_mtime_ns, found.st_size, path))
            total = sum(size for _, size, _ in held)
            for _, size, path in sorted(held):
                if total <= limit:
                    break
                path.unlink()
                total -= size
        except OSError as error:
            logger.warning("the artwork cache %s could not be pruned: %s", self._root, error)

    @contextmanager
    def _lock(self, digest: str) -> Generator[None]:
        with self._guard:
            entry = self._in_flight.get(digest)
            if entry is None:
                entry = _HeldLock(threading.Lock())
                self._in_flight[digest] = entry
            entry.waiters += 1
        entry.lock.acquire()
        try:
            yield
        finally:
            entry.lock.release()
            with self._guard:
                entry.waiters -= 1
                if entry.waiters == 0 and self._in_flight.get(digest) is entry:
                    del self._in_flight[digest]


#: Poster filenames read from a target's own folder, best first. These are the
#: names the whole ecosystem of managers, scrapers and players already writes
#: and reads, so an existing library has them on disk before this host ever
#: sees it. Honouring them is what lets a deployment with no metadata
#: credential — or no network at all — still show the art it already has.
LOCAL_POSTER_NAMES = tuple(
    f"{stem}{suffix}"
    for stem in ("poster", "folder", "cover")
    # `.jpeg` as well as `.jpg`: the extension only narrows the search, and the
    # bytes decide the type, so accepting both spellings costs nothing.
    for suffix in (".jpg", ".jpeg", ".png", ".webp")
)

#: Leading bytes that identify each storable image. Local files are named by
#: whoever organized the library rather than typed by a server, so the format
#: is read out of the bytes: an extension is a claim, not evidence, and what
#: this host serves as an image must be one.
_MAGIC: tuple[tuple[bytes, str], ...] = (
    (b"\xff\xd8\xff", "image/jpeg"),
    (b"\x89PNG\r\n\x1a\n", "image/png"),
)


def _sniffed(body: bytes) -> str | None:
    """The content type of an image, or ``None`` for anything that is not one."""

    for prefix, content_type in _MAGIC:
        if body.startswith(prefix):
            return content_type
    if body[:4] == b"RIFF" and body[8:12] == b"WEBP":
        return "image/webp"
    return None


class LocalPosterIndex:
    """Which file beside the media is a target's poster.

    Local art wins over a provider's because it is the only art anyone chose:
    a poster sitting in the target's folder was put there deliberately, by the
    operator or by whatever managed the library before this host did, and
    answering with a provider's current artwork would silently overrule it.

    The name-to-file answer is memoized on the folder's modification time,
    which changes exactly when a file inside it is added, renamed or removed.
    Library pages probe returned rows after pagination; other projections may
    probe the full collection. A cached folder needs one ``stat`` rather than
    a dozen filename probes. The bytes are never cached: only the choice of
    file is, so a poster replaced in place is served new without anything to
    invalidate.
    """

    def __init__(self, *, capacity: int = 4096) -> None:
        if capacity < 1:
            raise ValueError("local poster index capacity must be positive")
        self._capacity = capacity
        self._guard = threading.Lock()
        self._seen: OrderedDict[str, tuple[int, Path | None]] = OrderedDict()

    def has(self, directory: str | None) -> bool:
        """Whether this folder holds a poster, without reading one."""

        return self.path(directory) is not None

    def path(self, directory: str | None) -> Path | None:
        """The poster file in this folder, or ``None``."""

        if not directory:
            return None
        folder = Path(directory)
        try:
            stamp = folder.stat().st_mtime_ns
        except OSError:
            # A target whose folder is gone, unreadable or on an unmounted
            # share has no local art; the provider's is what is left.
            return None
        with self._guard:
            remembered = self._seen.get(directory)
            if remembered is not None and remembered[0] == stamp:
                self._seen.move_to_end(directory)
                return remembered[1]
        found = self._search(folder)
        with self._guard:
            self._seen[directory] = (stamp, found)
            self._seen.move_to_end(directory)
            while len(self._seen) > self._capacity:
                self._seen.popitem(last=False)
        return found

    def read(self, directory: str | None) -> Artwork | None:
        """This folder's poster as servable bytes, or ``None``.

        A file that is unreadable, oversized or not an image at all answers
        ``None`` rather than raising: the caller's next move is the provider's
        artwork, and a mis-named file in one folder is not a failed request.
        """

        found = self.path(directory)
        if found is None:
            return None
        try:
            # One byte past the cap, for the reason the fetcher reads one past.
            with found.open("rb") as handle:
                body = handle.read(MAX_ARTWORK_BYTES + 1)
        except OSError:
            return None
        if not body or len(body) > MAX_ARTWORK_BYTES:
            return None
        content_type = _sniffed(body)
        if content_type is None:
            return None
        # Addressed by content, not by path: two targets sharing a poster share
        # an ``ETag``, and editing one in place changes it.
        return Artwork(content_type, body, hashlib.sha256(body).hexdigest())

    @staticmethod
    def _search(folder: Path) -> Path | None:
        for name in LOCAL_POSTER_NAMES:
            candidate = folder / name
            try:
                if candidate.is_file():
                    return candidate
            except OSError:
                continue
        return None


def poster_url_of(result: MetadataResult) -> str:
    """The poster among a resolved document's images, or ``""``."""

    return next((image.remote_url for image in result.images if image.kind == "poster"), "")


def fanart_url_of(result: MetadataResult) -> str:
    """The fanart backdrop among a resolved document's images, or ``""``."""

    return next((image.remote_url for image in result.images if image.kind == "fanart"), "")


class PosterDirectory:
    """Which provider URL holds the poster for one metadata identifier.

    A search answer already carries every candidate's poster URL, so the add
    page's thumbnails are answered from what the reader's own search returned
    rather than by looking each hit up again — twenty lookups per keystroke of
    a term the provider has already answered.

    The remembered answers are a cache of the current session's searches, not a
    record: an identifier this host has forgotten is resolved through ``lookup``
    the way any other identifier is, so a bookmarked page still shows artwork.
    """

    def __init__(
        self,
        providers: MetadataProviderService,
        kinds: Callable[[], tuple[str, ...]],
        *,
        capacity: int = 512,
    ) -> None:
        if capacity < 1:
            raise ValueError("poster directory capacity must be positive")
        self._providers = providers
        self._kinds = kinds
        self._capacity = capacity
        self._guard = threading.Lock()
        self._seen: OrderedDict[tuple[str, str], str] = OrderedDict()

    def remember(self, candidates: Iterable[MetadataCandidate]) -> None:
        """Record what one search answered, evicting the oldest terms first."""

        with self._guard:
            for candidate in candidates:
                if not candidate.poster_url:
                    continue
                identity = (candidate.identifier.namespace, candidate.identifier.value)
                self._hold(identity, candidate.poster_url)

    def _hold(self, identity: tuple[str, str], url: str) -> None:
        """Keep one answer within the bound; the caller holds the guard."""

        self._seen[identity] = url
        self._seen.move_to_end(identity)
        while len(self._seen) > self._capacity:
            self._seen.popitem(last=False)

    def poster_url(self, identifier: MetadataIdentifier) -> str:
        """The poster URL for one identifier, or ``""`` where there is none.

        Every kind this host can add is tried rather than one chosen from the
        namespace: a namespace is a provider's numbering, not a media type, and
        deciding which is which here would be the media-kind branch core does
        not get to have.
        """

        identity = (identifier.namespace, identifier.value)
        with self._guard:
            remembered = self._seen.get(identity)
        if remembered:
            return remembered
        for name in self._kinds():
            try:
                kind = MetadataKind(name)
            except ValueError:
                continue
            try:
                result = self._providers.resolve(MetadataLookup(kind, identifier))
            except (ActivationError, LookupError, ValueError):
                continue
            if result is None:
                continue
            found = poster_url_of(result)
            if found:
                with self._guard:
                    self._hold(identity, found)
                return found
        return ""

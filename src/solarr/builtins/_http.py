"""URL checks shared by the built-in adapters."""

from __future__ import annotations

from concurrent.futures import Future
from concurrent.futures import TimeoutError as FutureTimeout
from contextlib import AbstractContextManager, suppress
from http.client import HTTPConnection, HTTPMessage, HTTPResponse, HTTPSConnection
from socket import SHUT_RDWR, SOCK_STREAM, create_connection, getaddrinfo, socket
from ssl import SSLContext
from threading import BoundedSemaphore, Lock, Thread, Timer, current_thread
from typing import IO, Any, cast, override
from urllib.parse import urlsplit
from urllib.request import (
    HTTPHandler,
    HTTPRedirectHandler,
    HTTPSHandler,
    OpenerDirector,
    Request,
    build_opener,
)

from solarr_plugin_api import call_deadline, deadline_remaining, http_origin

__all__ = [
    "credential_urlopen",
    "credential_urlopen_no_redirect",
    "deadline_budget",
    "deadline_urlopen",
    "read_capped",
    "read_response",
    "remaining_timeout",
    "require_http_url",
]

_TIMER_LOCK = Lock()
_SOCKET_TIMERS: dict[int, tuple[socket, Timer]] = {}
_ACTIVE_TIMERS: set[Timer] = set()
#: Name lookups run on their own daemon threads, so a resolver that never
#: answers holds one of them, never the caller's: ``getaddrinfo`` cannot be
#: interrupted. One lookup per host and port is in flight at a time,
#: so a host that never resolves holds one thread however often it is asked
#: for, and other hosts keep resolving.
_LOOKUP_THREADS = 8
_LOOKUP_SLOTS = BoundedSemaphore(_LOOKUP_THREADS)
_LOOKUP_LOCK = Lock()
_LOOKUPS: dict[tuple[str, int], Future[list[Any]]] = {}


def _lookup(host: str, port: int, wait: float | None) -> Future[list[Any]]:
    key = (host, port)
    with _LOOKUP_LOCK:
        pending = _LOOKUPS.get(key)
        if pending is not None:
            return pending
    # A burst across many hosts waits for a slot, within the caller's time.
    if not _LOOKUP_SLOTS.acquire(timeout=wait):
        raise TimeoutError(f"name lookup for {host} exceeded its deadline")
    with _LOOKUP_LOCK:
        pending = _LOOKUPS.get(key)
        if pending is not None:
            _LOOKUP_SLOTS.release()
            return pending
        future: Future[list[Any]] = Future()
        _LOOKUPS[key] = future

    def resolve() -> None:
        try:
            future.set_result(getaddrinfo(host, port, 0, SOCK_STREAM))
        except BaseException as error:  # noqa: BLE001 -- handed to every waiter
            future.set_exception(error)
        finally:
            with _LOOKUP_LOCK:
                if _LOOKUPS.get(key) is future:
                    del _LOOKUPS[key]
            _LOOKUP_SLOTS.release()

    try:
        # Daemon: a lookup the resolver never answers must not hold up exit.
        Thread(target=resolve, name="solarr-dns", daemon=True).start()
    except BaseException:
        with _LOOKUP_LOCK:
            del _LOOKUPS[key]
        _LOOKUP_SLOTS.release()
        raise
    return future


def deadline_budget(timeout: float) -> AbstractContextManager[None]:
    """Apply one monotonic budget across a built-in adapter operation.

    It is the plugin contract's call deadline: the host's own deadline for
    the call bounds whatever budget the adapter sets for itself.
    """

    return call_deadline(timeout)


def remaining_timeout(configured: float) -> float:
    remaining = deadline_remaining()
    if remaining is None:
        return configured
    if remaining <= 0:
        raise TimeoutError("external call deadline exceeded")
    return min(configured, remaining)


def read_response(response: HTTPResponse, *, limit: int | None = None) -> bytes:
    """Read in chunks and check the shared deadline between body reads."""

    chunks: list[bytes] = []
    received = 0
    while limit is None or received <= limit:
        remaining_timeout(float("inf"))
        size = 64 * 1024 if limit is None else min(64 * 1024, limit + 1 - received)
        chunk = response.read(size)
        if not chunk:
            break
        chunks.append(chunk)
        received += len(chunk)
    return b"".join(chunks)


def read_capped(response: HTTPResponse, *, limit: int, source: str) -> bytes:
    """The whole body, or a refusal once it passes ``limit`` bytes."""

    payload = read_response(response, limit=limit)
    if len(payload) > limit:
        raise ValueError(f"{source} response exceeded {limit} bytes")
    return payload


class _SameOriginRedirectHandler(HTTPRedirectHandler):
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
        if http_origin(req.full_url) != http_origin(newurl):
            fp.close()
            raise ValueError("credential-bearing request refused a cross-origin redirect")
        redirected = super().redirect_request(req, fp, code, msg, headers, newurl)
        if redirected is not None:
            original_timeout = getattr(req, "timeout", None)
            redirected.timeout = remaining_timeout(
                30.0 if original_timeout is None else original_timeout
            )
        return redirected


class _NoRedirectHandler(HTTPRedirectHandler):
    @override
    def redirect_request(
        self,
        req: Request,
        fp: IO[bytes],
        code: int,
        msg: str,
        headers: HTTPMessage,
        newurl: str,
    ) -> None:
        del req, fp, code, msg, headers, newurl


def _bounded_connection(
    address: tuple[str, int], timeout: object = None, source_address: object = None
) -> socket:
    """``socket.create_connection`` with the name lookup bounded too.

    A connect timeout covers the TCP handshake only; a DNS server that never
    answers would hold the caller until the system resolver gives up. The
    lookup runs on a resolver thread and the caller stops waiting at its
    timeout or the active deadline, whichever is first.
    """

    host, port = address
    limit = float(timeout) if isinstance(timeout, int | float) else float("inf")
    wait = remaining_timeout(limit)
    lookup = _lookup(host, port, None if wait == float("inf") else wait)
    try:
        wait = remaining_timeout(limit)
        addresses = lookup.result(timeout=None if wait == float("inf") else wait)
    except FutureTimeout:
        raise TimeoutError(f"name lookup for {host} exceeded its deadline") from None
    failure: OSError | None = None
    for _family, _type, _protocol, _name, sockaddr in addresses:
        remaining = remaining_timeout(limit)
        try:
            return create_connection(
                (str(sockaddr[0]), port),
                cast(Any, timeout) if remaining == float("inf") else remaining,
                cast(Any, source_address),
            )
        except OSError as error:
            failure = error
    raise failure if failure is not None else OSError(f"no address found for {host}")


class _DeadlineConnection:
    def _bound_lookup(self) -> None:
        cast(Any, self)._create_connection = _bounded_connection

    def _arm_deadline(self) -> None:
        remaining = deadline_remaining()
        active = getattr(self, "sock", None)
        if remaining is None or not isinstance(active, socket):
            return
        timer = Timer(max(0.001, remaining), _expire_socket, (active,))
        timer.daemon = True
        timer.name = "solarr-http-deadline"
        with _TIMER_LOCK:
            _SOCKET_TIMERS[id(active)] = (active, timer)
            _ACTIVE_TIMERS.add(timer)
        timer.start()


class _DeadlineHTTPResponse(HTTPResponse):
    """One response owns its socket timer until body EOF or explicit close."""

    def __init__(
        self,
        sock: socket,
        debuglevel: int = 0,
        method: str | None = None,
        url: str | None = None,
    ) -> None:
        self._deadline_timer = _claim_socket_timer(sock)
        try:
            super().__init__(sock, debuglevel, method, url)
        except BaseException:
            self._retire_deadline()
            raise

    @override
    def close(self) -> None:
        self._retire_deadline()
        super().close()

    def _close_conn(self) -> None:
        self._retire_deadline()
        fp = self.fp
        cast("Any", self).fp = None
        fp.close()

    def _retire_deadline(self) -> None:
        timer = self._deadline_timer
        if timer is not None:
            self._deadline_timer = None
            _cancel_timer(timer)


def _claim_socket_timer(active: socket) -> Timer | None:
    with _TIMER_LOCK:
        registered = _SOCKET_TIMERS.get(id(active))
        if registered is None or registered[0] is not active:
            return None
        del _SOCKET_TIMERS[id(active)]
        return registered[1]


def _cancel_socket_timer(active: socket) -> None:
    timer = _claim_socket_timer(active)
    if timer is not None:
        _cancel_timer(timer)


def _cancel_timer(timer: Timer) -> None:
    timer.cancel()
    with _TIMER_LOCK:
        _ACTIVE_TIMERS.discard(timer)
    timer.join()


def _expire_socket(active: socket) -> None:
    timer = current_thread()
    try:
        _close_socket(active)
    finally:
        if isinstance(timer, Timer):
            with _TIMER_LOCK:
                registered = _SOCKET_TIMERS.get(id(active))
                if registered is not None and registered == (active, timer):
                    del _SOCKET_TIMERS[id(active)]
                _ACTIVE_TIMERS.discard(timer)


def active_deadline_timer_count() -> int:
    """Test seam for proving completed response timers do not accumulate."""

    with _TIMER_LOCK:
        return len(_ACTIVE_TIMERS)


def _close_socket(active: socket) -> None:
    with suppress(OSError):
        active.shutdown(SHUT_RDWR)
    active.close()


class _DeadlineHTTPConnection(_DeadlineConnection, HTTPConnection):
    response_class = _DeadlineHTTPResponse

    @override
    def connect(self) -> None:
        self._bound_lookup()
        super().connect()
        self._arm_deadline()

    @override
    def close(self) -> None:
        active = self.sock
        if active is not None:
            _cancel_socket_timer(active)
        super().close()


class _DeadlineHTTPSConnection(_DeadlineConnection, HTTPSConnection):
    response_class = _DeadlineHTTPResponse

    @override
    def connect(self) -> None:
        self._bound_lookup()
        super().connect()
        self._arm_deadline()

    @override
    def close(self) -> None:
        active = self.sock
        if active is not None:
            _cancel_socket_timer(active)
        super().close()


class _DeadlineHTTPHandler(HTTPHandler):
    @override
    def http_open(self, req: Request) -> HTTPResponse:
        return self.do_open(_DeadlineHTTPConnection, req)


class _DeadlineHTTPSHandler(HTTPSHandler):
    def __init__(self, *, context: SSLContext | None = None) -> None:
        super().__init__(context=context)
        self._deadline_context = context

    @override
    def https_open(self, req: Request) -> HTTPResponse:
        return self.do_open(_DeadlineHTTPSConnection, req, context=self._deadline_context)


_CREDENTIAL_OPENER: OpenerDirector = build_opener(
    _SameOriginRedirectHandler(), _DeadlineHTTPHandler(), _DeadlineHTTPSHandler()
)
_NO_REDIRECT_CREDENTIAL_OPENER: OpenerDirector = build_opener(
    _NoRedirectHandler(), _DeadlineHTTPHandler(), _DeadlineHTTPSHandler()
)
_DEADLINE_OPENER: OpenerDirector = build_opener(_DeadlineHTTPHandler(), _DeadlineHTTPSHandler())


def credential_urlopen(request: str | Request, *, timeout: float) -> HTTPResponse:
    """Open a credential-bearing request while keeping redirects on its origin."""

    return cast(
        HTTPResponse,
        _CREDENTIAL_OPENER.open(request, timeout=remaining_timeout(timeout)),
    )


def credential_urlopen_no_redirect(request: str | Request, *, timeout: float) -> HTTPResponse:
    """Open a credential-bearing request without following redirects."""

    return cast(
        HTTPResponse,
        _NO_REDIRECT_CREDENTIAL_OPENER.open(request, timeout=remaining_timeout(timeout)),
    )


def deadline_urlopen(request: str | Request, *, timeout: float) -> HTTPResponse:
    """Open an anonymous request under the active absolute deadline."""

    return cast(
        HTTPResponse,
        _DEADLINE_OPENER.open(request, timeout=remaining_timeout(timeout)),
    )


def require_http_url(url: str, label: str) -> str:
    """Refuse anything urlopen would happily fetch that is not HTTP.

    ``file:`` and ``data:`` URLs reach the host's own filesystem, so a
    configured or indexer-supplied URL is checked before it is opened.
    """

    scheme = urlsplit(url).scheme.lower()
    if scheme not in ("http", "https"):
        raise ValueError(f"{label} must be an http or https URL")
    return url

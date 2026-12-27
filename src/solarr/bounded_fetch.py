"""One outgoing HTTP read whose whole duration and size are bounded."""

from __future__ import annotations

import http.client
from concurrent.futures import Future
from threading import Thread
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

__all__ = ["FetchError", "bounded_fetch"]


class FetchError(RuntimeError):
    """The read failed; the text completes a sentence that names the service."""


def bounded_fetch(
    url: str, *, headers: dict[str, str], timeout: float, max_bytes: int, thread_name: str
) -> bytes:
    """Read ``url``, giving up after ``timeout`` seconds in all."""

    if urlsplit(url).scheme.lower() not in ("http", "https"):
        raise ValueError("the URL must be an http or https URL")
    request = Request(url, headers=headers)
    # On its own daemon thread: a socket timeout bounds one wait, not a lookup,
    # a redirect or an answer that drips, so the caller stops waiting instead.
    answer: Future[bytes] = Future()

    def fetch() -> None:
        try:
            with urlopen(request, timeout=timeout) as response:
                answer.set_result(response.read(max_bytes + 1))
        except BaseException as error:  # noqa: BLE001 -- handed to the caller
            answer.set_exception(error)

    Thread(target=fetch, name=thread_name, daemon=True).start()
    try:
        body = answer.result(timeout=timeout)
    except HTTPError as error:
        raise FetchError(f"returned HTTP {error.code}") from None
    except (URLError, TimeoutError, OSError, http.client.HTTPException) as error:
        raise FetchError(f"request failed: {error or 'timed out'}") from None
    if len(body) > max_bytes:
        raise FetchError("response exceeded size limit")
    return body

from __future__ import annotations

import os
from http.client import HTTPException
from http.server import BaseHTTPRequestHandler
from multiprocessing import active_children, get_context
from threading import enumerate as enumerate_threads
from time import monotonic, sleep
from typing import ClassVar, override
from urllib.error import HTTPError

import pytest

from solarr.builtins._http import (
    active_deadline_timer_count,
    deadline_budget,
    deadline_urlopen,
    read_response,
)
from solarr.builtins._newznab import NewznabIndexer
from solarr.builtins._qbittorrent import QbittorrentClient
from solarr.plugins.adapter_deadlines import _invoke, call_with_timeout
from solarr_plugin_api import DownloadRequest, IndexerQuery, Release

from .conftest import QuietHandler, serve


class _FastServer(QuietHandler):
    def do_GET(self) -> None:
        payload = b"ok"
        self.send_response(200)
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)


class _ErrorServer(QuietHandler):
    def do_GET(self) -> None:
        self.send_error(500)


def test_successful_response_reads_retire_absolute_deadline_timers() -> None:
    assert active_deadline_timer_count() == 0
    assert not [thread for thread in enumerate_threads() if thread.name == "solarr-http-deadline"]
    with serve(_FastServer) as url:
        for _ in range(20):
            with deadline_budget(60), deadline_urlopen(url, timeout=10) as response:
                assert read_response(response) == b"ok"

    assert active_deadline_timer_count() == 0
    assert not [thread for thread in enumerate_threads() if thread.name == "solarr-http-deadline"]


def test_failed_response_handoff_retires_absolute_deadline_timer() -> None:
    assert active_deadline_timer_count() == 0
    with serve(_ErrorServer) as url, deadline_budget(60), pytest.raises(HTTPError):
        deadline_urlopen(url, timeout=10)

    assert active_deadline_timer_count() == 0
    assert not [thread for thread in enumerate_threads() if thread.name == "solarr-http-deadline"]


class _TrickleServer(QuietHandler):
    mode: ClassVar[str] = "body"
    redirected: ClassVar[bool] = False

    def do_GET(self) -> None:
        if type(self).redirected and self.path.startswith("/api?"):
            sleep(0.08)
            self.send_response(302)
            self.send_header("Location", "/slow")
            self.end_headers()
            return
        if type(self).mode == "headers":
            for byte in b"HTTP/1.1 200 OK\r\nContent-Length: 100\r\n\r\n":
                try:
                    self.wfile.write(bytes((byte,)))
                    self.wfile.flush()
                except (BrokenPipeError, ConnectionResetError):
                    return
                sleep(0.01)
            return
        self.send_response(200)
        self.send_header("Content-Length", "100")
        self.end_headers()
        for _ in range(100):
            try:
                self.wfile.write(b"x")
                self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError):
                return
            sleep(0.01)


@pytest.mark.parametrize("mode", ("headers", "body"))
def test_newznab_absolute_deadline_interrupts_header_and_body_trickles(mode: str) -> None:
    _TrickleServer.mode = mode
    _TrickleServer.redirected = False
    with serve(_TrickleServer) as url:
        adapter = NewznabIndexer({"url": url, "api_key": "secret"}, protocol="torrent")
        started = monotonic()
        with pytest.raises((HTTPException, OSError, TimeoutError)):
            adapter.search_with_timeout(IndexerQuery("arrival"), 0.08)
        elapsed = monotonic() - started

    assert elapsed < 0.25


def test_newznab_redirect_uses_the_original_monotonic_budget() -> None:
    _TrickleServer.mode = "body"
    _TrickleServer.redirected = True
    with serve(_TrickleServer) as url:
        adapter = NewznabIndexer({"url": url, "api_key": "secret"}, protocol="torrent")
        started = monotonic()
        with pytest.raises((OSError, TimeoutError)):
            adapter.search_with_timeout(IndexerQuery("arrival"), 0.12)
        elapsed = monotonic() - started

    assert elapsed < 0.25


def test_owned_process_bounds_builtin_setup_and_reclaims_the_child() -> None:
    _TrickleServer.mode = "headers"
    _TrickleServer.redirected = False
    with serve(_TrickleServer) as url:
        adapter = NewznabIndexer({"url": url, "api_key": "secret"}, protocol="torrent")
        started = monotonic()
        with pytest.raises(TimeoutError, match="external call deadline exceeded"):
            call_with_timeout(
                adapter,
                "search_with_timeout",
                (IndexerQuery("arrival"), 5.0),
                0.08,
            )
        elapsed = monotonic() - started

    assert elapsed < 0.75
    assert not [child for child in active_children() if child.name == "solarr-adapter-call"]


class _CrashingAdapter:
    def crash(self) -> None:
        os._exit(7)


def test_owned_process_reports_a_plugin_process_crash() -> None:
    # The deadline covers interpreter spawn and re-import, which under a parallel
    # run can exceed a second; the crash itself still returns at once.
    with pytest.raises(RuntimeError, match="exited without a result"):
        call_with_timeout(_CrashingAdapter(), "crash", (), 30.0)
    assert not [child for child in active_children() if child.name == "solarr-adapter-call"]


class _LateAdapter:
    def answer(self) -> str:
        return "late"


def test_a_late_result_is_dropped_quietly_when_the_parent_stopped_reading(
    capfd: pytest.CaptureFixture[str],
) -> None:
    # Past its deadline (or after a restart) the parent has closed its
    # end; the spawned child's result then meets a broken pipe, which must not
    # escape as a traceback on the server's stderr.
    context = get_context("spawn")
    receive, send = context.Pipe(duplex=False)
    receive.close()
    child = context.Process(target=_invoke, args=(send, _LateAdapter(), "answer", (), {}))
    child.start()
    send.close()
    child.join(timeout=30)

    assert child.exitcode == 0
    assert capfd.readouterr().err == ""


class _QbittorrentBudgetServer(BaseHTTPRequestHandler):
    login_count: ClassVar[int] = 0
    add_count: ClassVar[int] = 0

    def do_GET(self) -> None:
        sleep(0.03)
        self.send_response(302)
        self.send_header("Location", f"magnet:?xt=urn:btih:{'a' * 40}")
        self.end_headers()

    def do_POST(self) -> None:
        length = int(self.headers.get("Content-Length") or "0")
        self.rfile.read(length)
        sleep(0.03)
        if self.path == "/api/v2/auth/login":
            type(self).login_count += 1
            self.send_response(200)
            self.send_header("Set-Cookie", "SID=budget")
            self.send_header("Content-Length", "3")
            self.end_headers()
            payload = b"Ok."
            if type(self).login_count == 1:
                self.wfile.write(payload)
                return
        else:
            type(self).add_count += 1
            if type(self).add_count == 1:
                self.send_response(403)
                self.end_headers()
                return
            self.send_response(200)
            self.send_header("Content-Length", "3")
            self.end_headers()
            payload = b"Ok."
        for byte in payload:
            try:
                self.wfile.write(bytes((byte,)))
                self.wfile.flush()
            except BrokenPipeError:
                return
            sleep(0.03)

    @override
    def log_message(self, format: str, *_args: object) -> None:
        del format


def test_qbittorrent_budget_spans_fetch_auth_retry_and_body_reads() -> None:
    _QbittorrentBudgetServer.login_count = 0
    _QbittorrentBudgetServer.add_count = 0
    with serve(_QbittorrentBudgetServer) as url:
        adapter = QbittorrentClient(
            {"url": url, "username": "user", "password": "secret", "timeout": "5"}
        )
        request = DownloadRequest(Release("Arrival", f"{url}/release.torrent", protocol="torrent"))
        started = monotonic()
        with pytest.raises((OSError, TimeoutError)):
            adapter.add_with_timeout(request, 0.14)
        elapsed = monotonic() - started

    assert elapsed < 0.3
    assert _QbittorrentBudgetServer.login_count >= 1
    assert _QbittorrentBudgetServer.add_count == 1

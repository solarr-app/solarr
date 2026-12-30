"""When a download client is done with a transfer, and which transfers are its own (ADR-0071).

The adapters run against controlled HTTP servers, so each answer crosses the
client's real request grammar: login, query strings and JSON bodies.
"""

from __future__ import annotations

import json
import time
from collections.abc import Iterator
from pathlib import Path
from typing import ClassVar
from urllib.parse import parse_qs, urlsplit

import pytest

from solarr.builtins._qbittorrent import QbittorrentClient
from solarr.builtins._sabnzbd import SabnzbdClient
from solarr.plugins.runtime import AdapterRuntime
from solarr_plugin_api import DownloadHandle, DownloadState, ProbeResult

from .conftest import QuietHandler, serve

_SID = "SID=controlled-session"


class _Qbittorrent(QuietHandler):
    """A qBittorrent holding the torrents a test gives it, under its preferences."""

    torrents: ClassVar[list[dict[str, object]]] = []
    preferences: ClassVar[dict[str, object] | None] = None
    requests: ClassVar[list[str]] = []

    def _json(self, payload: object) -> None:
        body = json.dumps(payload).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        type(self).requests.append(self.path)
        if _SID not in (self.headers.get("Cookie") or ""):
            self.send_response(403)
            self.end_headers()
            return
        url = urlsplit(self.path)
        query = parse_qs(url.query)
        if url.path == "/api/v2/torrents/info":
            torrents = type(self).torrents
            if "hashes" in query:
                torrents = [entry for entry in torrents if entry.get("hash") in query["hashes"]]
            if "category" in query:
                torrents = [
                    entry for entry in torrents if entry.get("category") in query["category"]
                ]
            self._json(torrents)
        elif url.path == "/api/v2/torrents/files":
            self._json([{"name": "Release/file.mkv"}])
        elif url.path == "/api/v2/app/preferences" and type(self).preferences is not None:
            self._json(type(self).preferences)
        else:
            self.send_response(500)
            self.end_headers()

    def do_POST(self) -> None:
        self.rfile.read(int(self.headers.get("Content-Length") or "0"))
        if self.path == "/api/v2/auth/login":
            self.send_response(200)
            self.send_header("Set-Cookie", f"{_SID}; HttpOnly; path=/")
            self.send_header("Content-Length", "3")
            self.end_headers()
            self.wfile.write(b"Ok.")
            return
        self.send_response(404)
        self.end_headers()


@pytest.fixture
def qbittorrent() -> Iterator[str]:
    _Qbittorrent.torrents = []
    _Qbittorrent.preferences = None
    _Qbittorrent.requests = []
    with serve(_Qbittorrent) as url:
        yield url


def _client(url: str, category: str = "solarr") -> QbittorrentClient:
    return QbittorrentClient(
        {"url": url, "username": "admin", "password": "secret", "category": category}
    )


def _torrent(state: str = "stoppedUP", **limits: object) -> dict[str, object]:
    """A finished torrent with no share limits of its own unless a test states them."""

    return {
        "hash": "a" * 40,
        "category": "solarr",
        "state": state,
        "progress": 1.0,
        "save_path": "/downloads",
        "ratio": 0.5,
        "ratio_limit": -1,
        "seeding_time": 600,
        "seeding_time_limit": -1,
        "inactive_seeding_time_limit": -1,
        "last_activity": int(time.time()),
        **limits,
    }


@pytest.mark.parametrize(
    ("torrent", "preferences", "met"),
    [
        # Its own ratio limit, reached within upstream's 0.001 tolerance.
        (_torrent(ratio=0.9995, ratio_limit=1.0), None, True),
        (_torrent(ratio=0.99, ratio_limit=1.0), None, False),
        # Still uploading past its limit: qBittorrent has not stopped it yet.
        (_torrent("uploading", ratio=2.0, ratio_limit=1.0), None, False),
        (_torrent("stalledUP", ratio=2.0, ratio_limit=1.0), None, False),
        # qBittorrent 4's name for the stopped state.
        (_torrent("pausedUP", ratio=2.0, ratio_limit=1.0), None, True),
        # -2 defers to the global preference, which counts only while enabled.
        (
            _torrent(ratio=2.0, ratio_limit=-2),
            {"max_ratio_enabled": True, "max_ratio": 2.0},
            True,
        ),
        (
            _torrent(ratio=2.0, ratio_limit=-2),
            {"max_ratio_enabled": False, "max_ratio": 1.0},
            False,
        ),
        # The global limit is met by the ratio rounded to two places.
        (
            _torrent(ratio=0.996, ratio_limit=-2),
            {"max_ratio_enabled": True, "max_ratio": 1.0},
            True,
        ),
        (
            _torrent(ratio=0.994, ratio_limit=-2),
            {"max_ratio_enabled": True, "max_ratio": 1.0},
            False,
        ),
        # Seeding time in minutes, measured in seconds.
        (_torrent(seeding_time=3600, seeding_time_limit=60), None, True),
        (_torrent(seeding_time=3599, seeding_time_limit=60), None, False),
        (
            _torrent(seeding_time=7200, seeding_time_limit=-2),
            {"max_seeding_time_enabled": True, "max_seeding_time": 120},
            True,
        ),
        # Inactive time, from the last activity until now.
        (
            _torrent(last_activity=int(time.time()) - 3600, inactive_seeding_time_limit=10),
            None,
            True,
        ),
        (
            _torrent(last_activity=int(time.time()), inactive_seeding_time_limit=10),
            None,
            False,
        ),
        (
            _torrent(last_activity=int(time.time()) - 3600, inactive_seeding_time_limit=-2),
            {"max_inactive_seeding_time_enabled": True, "max_inactive_seeding_time": 10},
            True,
        ),
        # Stopped with no limit at all: a person paused it, so it is not done.
        (_torrent(), None, False),
        # A version without the inactive limit simply has none.
        (
            {
                key: value
                for key, value in _torrent(ratio=2.0, ratio_limit=1.0).items()
                if key != "inactive_seeding_time_limit"
            },
            None,
            True,
        ),
        # Deferring to preferences that could not be read leaves it unknown.
        (_torrent(ratio_limit=-2), None, None),
    ],
)
def test_qbittorrent_is_done_with_a_torrent_it_stopped_at_a_reached_limit(
    qbittorrent: str,
    torrent: dict[str, object],
    preferences: dict[str, object] | None,
    met: bool | None,
) -> None:
    _Qbittorrent.torrents = [torrent]
    _Qbittorrent.preferences = preferences

    status = _client(qbittorrent).status(DownloadHandle("a" * 40))

    assert status.state is DownloadState.COMPLETED
    assert status.seed_goal_met is met


def test_qbittorrent_reads_global_limits_only_for_a_torrent_that_defers_to_them(
    qbittorrent: str,
) -> None:
    _Qbittorrent.torrents = [_torrent(ratio=2.0, ratio_limit=1.0)]
    _Qbittorrent.preferences = {"max_ratio_enabled": True, "max_ratio": 1.0}

    assert _client(qbittorrent).status(DownloadHandle("a" * 40)).seed_goal_met is True
    assert not any("preferences" in path for path in _Qbittorrent.requests)


def test_qbittorrent_says_nothing_of_seeding_before_a_torrent_completes(qbittorrent: str) -> None:
    _Qbittorrent.torrents = [{**_torrent("downloading", ratio_limit=0), "progress": 0.5}]

    status = _client(qbittorrent).status(DownloadHandle("a" * 40))

    assert status.state is DownloadState.DOWNLOADING
    assert status.seed_goal_met is None


def test_qbittorrent_lists_only_its_category_without_reading_file_lists(qbittorrent: str) -> None:
    _Qbittorrent.torrents = [
        _torrent(ratio=2.0, ratio_limit=1.0),
        {**_torrent(), "hash": "b" * 40, "category": "radarr"},
        {**_torrent("downloading"), "hash": "c" * 40, "progress": 0.25},
    ]

    listed = _client(qbittorrent).transfers()

    assert listed is not None
    assert [(item.handle.id, item.state, item.seed_goal_met) for item in listed] == [
        ("a" * 40, DownloadState.COMPLETED, True),
        ("c" * 40, DownloadState.DOWNLOADING, None),
    ]
    assert all(item.files == () for item in listed)
    assert [path for path in _Qbittorrent.requests if "torrents/" in path] == [
        "/api/v2/torrents/info?category=solarr"
    ]


def test_qbittorrent_without_a_category_lists_nothing_as_its_own(qbittorrent: str) -> None:
    _Qbittorrent.torrents = [_torrent()]

    assert _client(qbittorrent, category="").transfers() is None
    assert _Qbittorrent.requests == []


class _Sabnzbd(QuietHandler):
    queue: ClassVar[list[dict[str, object]]] = []
    history: ClassVar[list[dict[str, object]]] = []
    modes: ClassVar[list[str]] = []

    def do_GET(self) -> None:
        mode = parse_qs(urlsplit(self.path).query)["mode"][0]
        type(self).modes.append(mode)
        payload = {mode: {"slots": type(self).queue if mode == "queue" else type(self).history}}
        body = json.dumps(payload).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


@pytest.fixture
def sabnzbd() -> Iterator[str]:
    _Sabnzbd.queue = []
    _Sabnzbd.history = []
    _Sabnzbd.modes = []
    with serve(_Sabnzbd) as url:
        yield url


def test_sabnzbd_lists_its_category_in_queue_and_history_and_is_done_once_complete(
    sabnzbd: str,
) -> None:
    _Sabnzbd.queue = [
        {"nzo_id": "queued", "cat": "Solarr", "status": "Downloading"},
        {"nzo_id": "theirs", "cat": "tv", "status": "Downloading"},
    ]
    _Sabnzbd.history = [
        {"nzo_id": "done", "category": "solarr", "status": "Completed", "storage": "/x"},
        {"nzo_id": "failed", "category": "solarr", "status": "Failed"},
        {"nzo_id": "other", "category": "movies", "status": "Completed"},
    ]
    client = SabnzbdClient({"url": sabnzbd, "api_key": "key", "category": "solarr"})

    listed = client.transfers()

    assert listed is not None
    assert [(item.handle.id, item.state, item.seed_goal_met) for item in listed] == [
        ("queued", DownloadState.DOWNLOADING, None),
        ("done", DownloadState.COMPLETED, True),
        ("failed", DownloadState.FAILED, None),
    ]
    # A listing does not walk each job's folder; the host asks status when it acts.
    assert all(item.files == () for item in listed)


def test_sabnzbd_without_a_category_lists_nothing_as_its_own(sabnzbd: str) -> None:
    client = SabnzbdClient({"url": sabnzbd, "api_key": "key"})

    assert client.transfers() is None
    assert _Sabnzbd.modes == []


_JOB = "Arrival.2016.1080p"


def _completed(storage: Path | str) -> dict[str, object]:
    return {
        "nzo_id": "done",
        "name": _JOB,
        "category": "solarr",
        "status": "Completed",
        "storage": str(storage),
    }


@pytest.mark.parametrize("delete_data", [True, False])
@pytest.mark.parametrize("reported", ["folder", "file"])
def test_sabnzbd_deletes_a_completed_jobs_own_folder_only_when_asked(
    sabnzbd: str, tmp_path: Path, delete_data: bool, reported: str
) -> None:
    output = tmp_path / "complete" / _JOB
    output.mkdir(parents=True)
    video = output / f"{_JOB}.mkv"
    video.write_bytes(b"video")
    (output / f"{_JOB}.nfo").write_text("info")
    # SABnzbd reports the folder for a multi-file job, the file for a single one.
    _Sabnzbd.history = [_completed(output if reported == "folder" else video)]
    client = SabnzbdClient({"url": sabnzbd, "api_key": "key", "category": "solarr"})

    client.remove(DownloadHandle("done"), delete_data=delete_data)

    # SABnzbd's del_files leaves a completed job's output; upstream deletes it.
    assert output.exists() is not delete_data
    assert output.parent.is_dir()


def test_sabnzbd_leaves_a_sorted_folder_other_jobs_share(sabnzbd: str, tmp_path: Path) -> None:
    season = tmp_path / "complete" / "Show" / "Season 1"
    season.mkdir(parents=True)
    other = season / "Show.S01E02.mkv"
    other.write_bytes(b"another job, still to import")
    _Sabnzbd.history = [_completed(season)]
    client = SabnzbdClient({"url": sabnzbd, "api_key": "key", "category": "solarr"})

    client.remove(DownloadHandle("done"), delete_data=True)

    assert other.is_file()


def test_sabnzbd_refuses_an_output_path_it_cannot_place_before_forgetting_the_job(
    sabnzbd: str,
) -> None:
    _Sabnzbd.history = [_completed("Downloads\\complete\\Arrival.2016.1080p")]
    client = SabnzbdClient({"url": sabnzbd, "api_key": "key", "category": "solarr"})

    with pytest.raises(ValueError, match="refusing to delete job output"):
        client.remove(DownloadHandle("done"), delete_data=True)

    # Only the history read: SABnzbd was not asked to drop the job.
    assert _Sabnzbd.modes == ["history"]


class _UnlistableClient:
    def probe(self) -> ProbeResult:
        return ProbeResult(True, "ready")


def test_a_client_without_the_listing_capability_answers_like_one_without_a_category() -> None:
    runtime = AdapterRuntime(_UnlistableClient(), "download client")

    assert runtime.invoke("transfers", (), {}, 5.0) is None

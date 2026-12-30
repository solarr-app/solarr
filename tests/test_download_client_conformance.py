from __future__ import annotations

import json
from collections.abc import Iterator
from importlib.metadata import entry_points
from pathlib import Path
from typing import ClassVar
from urllib.parse import parse_qs, urlsplit

import pytest

from solarr.plugins.registry import discover_download_clients
from solarr_plugin_api import (
    DownloadClient,
    DownloadHandle,
    DownloadRequest,
    DownloadState,
    Release,
    ReleaseFetchError,
)

from .conftest import QuietHandler, entry_point, serve

_TORRENT = (
    b"d4:infod6:lengthi3e4:name8:file.mkv12:piece lengthi16384e6:pieces20:aaaaaaaaaaaaaaaaaaaaee"
)
# Current qBittorrent (5.2+) issues a port-suffixed session cookie and
# answers login with 204 and an empty body; the adapter must accept both
# this and the older 200 "Ok." + "SID=" form.
_SID = "QBT_SID_8080=controlled-session"


class _QbittorrentHandler(QuietHandler):
    added_form: ClassVar[dict[str, list[str]]] = {}
    #: False answers the info request with no torrent, as for a hash it lacks.
    listed: ClassVar[bool] = True

    def _authenticated(self) -> bool:
        return _SID in (self.headers.get("Cookie") or "")

    def _respond(self, payload: bytes, content_type: str = "text/plain") -> None:
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def do_GET(self) -> None:
        if self.path == "/t/example.torrent":
            self._respond(_TORRENT, "application/x-bittorrent")
            return
        if self.path == "/t/redirect.torrent":
            self.send_response(301)
            self.send_header(
                "Location",
                "magnet:?xt=urn:btih:0123456789abcdef0123456789abcdef01234567&dn=Example",
            )
            self.end_headers()
            return
        if not self._authenticated():
            self.send_response(403)
            self.end_headers()
            return
        if self.path.startswith("/api/v2/app/version"):
            self._respond(b"v5.0.0")
        elif self.path.startswith("/api/v2/torrents/info"):
            payload = json.dumps(
                [{"state": "pausedUP", "progress": 1.0, "save_path": "/downloads"}]
                if type(self).listed
                else []
            ).encode()
            self._respond(payload, "application/json")
        elif self.path.startswith("/api/v2/torrents/files"):
            self._respond(json.dumps([{"name": "file.mkv"}]).encode(), "application/json")
        else:
            self.send_response(404)
            self.end_headers()

    def do_POST(self) -> None:
        length = int(self.headers.get("Content-Length") or "0")
        body = self.rfile.read(length)
        if self.path == "/api/v2/auth/login":
            fields = parse_qs(body.decode())
            if fields.get("username") == ["admin"] and fields.get("password") == [
                "controlled-secret"
            ]:
                self.send_response(204)
                self.send_header("Set-Cookie", f"{_SID}; HttpOnly; path=/")
                self.send_header("Content-Length", "0")
                self.end_headers()
            else:
                self._respond(b"Fails.")
            return
        if not self._authenticated():
            self.send_response(403)
            self.end_headers()
            return
        if self.path == "/api/v2/torrents/add":
            if self.headers.get("Content-Type") == "application/x-www-form-urlencoded":
                type(self).added_form = parse_qs(body.decode())
            # WebAPI 2.12+ accounting response; older servers answer "Ok.".
            accounting: dict[str, object] = {
                "added_torrent_ids": [],
                "failure_count": 0,
                "success_count": 1,
            }
            self._respond(json.dumps(accounting).encode(), "application/json")
        elif self.path == "/api/v2/torrents/delete":
            self._respond(b"")
        else:
            self.send_response(404)
            self.end_headers()


_NZB = b'<?xml version="1.0"?><nzb xmlns="http://www.newzbin.com/DTD/2003/nzb"></nzb>'
_NZO = "SABnzbd_nzo_controlled"


class _SabnzbdHandler(QuietHandler):
    """A SABnzbd whose transfer is already in history, unpacked and complete."""

    storage = ""

    def do_GET(self) -> None:
        if self.path.startswith("/t/example.nzb"):
            self._respond(_NZB, "application/x-nzb")
            return
        query = parse_qs(urlsplit(self.path).query)
        if query.get("apikey") != ["controlled-secret"]:
            self._respond(json.dumps({"error": "API Key Required"}).encode(), "application/json")
            return
        mode = (query.get("mode") or [""])[0]
        if mode == "version":
            self._json({"version": "4.3.3"})
        elif mode == "addurl":
            self._json({"status": True, "nzo_ids": [_NZO]})
        elif mode == "queue":
            # Already out of the queue, so the adapter must consult history.
            self._json({"queue": {"slots": []}})
        elif mode == "history":
            self._json(
                {
                    "history": {
                        "slots": [
                            {
                                "nzo_id": _NZO,
                                "status": "Completed",
                                "storage": type(self).storage,
                            }
                        ]
                    }
                }
            )
        else:
            self.send_response(404)
            self.end_headers()

    def _json(self, payload: object) -> None:
        self._respond(json.dumps(payload).encode(), "application/json")

    def _respond(self, payload: bytes, content_type: str = "text/plain") -> None:
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)


@pytest.fixture
def qbittorrent_server() -> Iterator[str]:
    _QbittorrentHandler.added_form = {}
    with serve(_QbittorrentHandler) as url:
        yield url


@pytest.fixture
def sabnzbd_server(tmp_path: Path) -> Iterator[str]:
    unpacked = tmp_path / "complete" / "Example.Release"
    unpacked.mkdir(parents=True)
    (unpacked / "file.mkv").write_bytes(b"solarr usenet payload")
    (unpacked / "subs").mkdir()
    (unpacked / "subs" / "file.srt").write_text("1")
    _SabnzbdHandler.storage = str(unpacked)
    with serve(_SabnzbdHandler) as url:
        yield url


@pytest.mark.parametrize(
    ("plugin_id", "configuration"),
    (
        (
            "org.solarr.qbittorrent",
            {"url": "{server}", "username": "admin", "password": "controlled-secret"},
        ),
        (
            "org.solarr.sabnzbd",
            {"url": "{sabnzbd}", "api_key": "controlled-secret"},
        ),
        (
            "example.pipeline.client",
            {"directory": "{tmp}"},
        ),
    ),
)
def test_every_download_client_crosses_the_same_contract(
    plugin_id: str,
    configuration: dict[str, str],
    qbittorrent_server: str,
    sabnzbd_server: str,
    tmp_path: Path,
) -> None:
    candidates = (
        *entry_points(group="solarr.download_clients"),
        entry_point(
            "pipeline-fake",
            "tests.fake_pipeline_plugins:download_client_definition",
            "solarr.download_clients",
        ),
    )
    registry = discover_download_clients(candidates)
    resolved = {
        name: value.replace("{server}", qbittorrent_server)
        .replace("{sabnzbd}", sabnzbd_server)
        .replace("{tmp}", str(tmp_path))
        for name, value in configuration.items()
    }
    adapter, normalized = registry.activate(plugin_id, 1, resolved)

    # Each adapter is fed the artifact its protocol actually carries; the
    # contract below is the same either way.
    source = (
        f"{sabnzbd_server}/t/example.nzb"
        if plugin_id == "org.solarr.sabnzbd"
        else f"{qbittorrent_server}/t/example.torrent"
    )
    protocol = "usenet" if plugin_id == "org.solarr.sabnzbd" else "torrent"
    manifest = next(item for item in registry.manifests if item.plugin_id == plugin_id)

    probe = adapter.probe()
    handle = adapter.add(
        DownloadRequest(
            Release("Example.Release.1080p.WEB-DL-GROUP", source, protocol=protocol),
            "solarr",
        )
    )
    status = adapter.status(handle)

    assert probe.ok
    assert "download" in manifest.capabilities
    assert protocol in manifest.capabilities
    assert normalized == resolved
    assert handle.id
    assert status.state is DownloadState.COMPLETED
    assert status.files
    assert all(isinstance(name, str) and name for name in status.files)

    adapter.remove(handle, delete_data=False)


def test_qbittorrent_reports_a_hash_it_does_not_list_as_missing(
    qbittorrent_server: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """qBittorrent lists no torrent for a hash while it loads after a restart."""

    registry = discover_download_clients()
    adapter, _normalized = registry.activate(
        "org.solarr.qbittorrent",
        1,
        {"url": qbittorrent_server, "username": "admin", "password": "controlled-secret"},
    )
    monkeypatch.setattr(_QbittorrentHandler, "listed", False)

    status = adapter.status(DownloadHandle("0123456789abcdef0123456789abcdef01234567"))

    assert status.state is DownloadState.FAILED and status.missing
    assert status.message == "transfer is unknown to the client"


def test_qbittorrent_accepts_an_indexer_redirect_to_a_magnet(
    qbittorrent_server: str,
) -> None:
    registry = discover_download_clients()
    adapter, _normalized = registry.activate(
        "org.solarr.qbittorrent",
        1,
        {
            "url": qbittorrent_server,
            "username": "admin",
            "password": "controlled-secret",
        },
    )
    source = f"{qbittorrent_server}/t/redirect.torrent"

    handle = adapter.add(
        DownloadRequest(
            Release("Example.Release.1080p.WEB-DL-GROUP", source, protocol="torrent"),
            "solarr",
        )
    )

    assert handle.id == "0123456789abcdef0123456789abcdef01234567"
    assert _QbittorrentHandler.added_form == {
        "category": ["solarr"],
        "urls": ["magnet:?xt=urn:btih:0123456789abcdef0123456789abcdef01234567&dn=Example"],
    }


def test_indexer_definitions_are_quarantined_in_the_download_client_group() -> None:
    wrong_kind = entry_point(
        "wrong-kind", "tests.fake_indexer_plugin:definition", "solarr.download_clients"
    )
    registry = discover_download_clients((wrong_kind,))
    assert registry.manifests == ()
    assert [item.status for item in registry.diagnostics] == ["broken"]


class _SabnzbdStateHandler(QuietHandler):
    """A SABnzbd whose two collections and recorded calls the test controls."""

    queue: ClassVar[list[dict[str, object]]] = []
    history: ClassVar[list[dict[str, object]]] = []
    paused: ClassVar[bool] = False
    add_status: ClassVar[object] = True
    categories: ClassVar[list[str] | None] = None
    key_error: ClassVar[str] = ""
    calls: ClassVar[list[dict[str, list[str]]]] = []

    def do_GET(self) -> None:
        query = parse_qs(urlsplit(self.path).query)
        type(self).calls.append(query)
        if query.get("apikey") != ["controlled-secret"]:
            self._json({"error": "API Key Required"}, status=403)
            return
        mode = (query.get("mode") or [""])[0]
        if mode == "version":
            self._json({"version": "4.3.3"})
        elif mode == "addurl":
            self._json({"status": type(self).add_status, "nzo_ids": [_NZO]})
        elif mode == "queue":
            self._json({"queue": {"paused": type(self).paused, "slots": type(self).queue}})
        elif mode == "get_cats" and type(self).key_error:
            self._json({"status": False, "error": type(self).key_error})
        elif mode == "get_cats" and type(self).categories is not None:
            self._json({"categories": type(self).categories})
        elif mode == "history":
            self._json({"history": {"slots": type(self).history}})
        else:
            self.send_response(404)
            self.end_headers()

    def _json(self, payload: object, *, status: int = 200) -> None:
        body = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def _sabnzbd(
    url: str,
    *,
    queue: list[dict[str, object]] | None = None,
    history: list[dict[str, object]] | None = None,
    add_status: object = True,
    paused: bool = False,
) -> DownloadClient:
    _SabnzbdStateHandler.queue = queue or []
    _SabnzbdStateHandler.paused = paused
    _SabnzbdStateHandler.history = history or []
    _SabnzbdStateHandler.add_status = add_status
    _SabnzbdStateHandler.calls = []
    registry = discover_download_clients()
    adapter, _ = registry.activate(
        "org.solarr.sabnzbd", 1, {"url": url, "api_key": "controlled-secret"}
    )
    return adapter


@pytest.fixture
def sabnzbd_state() -> Iterator[str]:
    with serve(_SabnzbdStateHandler) as url:
        yield url


@pytest.mark.parametrize(
    ("client_state", "expected"),
    (
        ("Queued", DownloadState.QUEUED),
        ("Paused", DownloadState.QUEUED),
        ("Downloading", DownloadState.DOWNLOADING),
        ("Verifying", DownloadState.DOWNLOADING),
        ("Extracting", DownloadState.DOWNLOADING),
    ),
)
def test_sabnzbd_queue_states_map_onto_the_contract(
    sabnzbd_state: str, client_state: str, expected: DownloadState
) -> None:
    adapter = _sabnzbd(sabnzbd_state, queue=[{"nzo_id": _NZO, "status": client_state}])

    status = adapter.status(DownloadHandle(_NZO))

    assert status.state is expected
    assert status.message == f"client state: {client_state.lower()}"
    assert status.files == ()


def test_sabnzbd_jobs_waiting_behind_the_active_one_are_queued(sabnzbd_state: str) -> None:
    """SABnzbd reports every running slot ``Downloading`` (api.py build_queue)."""

    adapter = _sabnzbd(
        sabnzbd_state,
        queue=[
            {"nzo_id": "SABnzbd_nzo_active", "status": "Downloading", "mbleft": "10"},
            {"nzo_id": "SABnzbd_nzo_waiting", "status": "Downloading", "mbleft": "20"},
            {"nzo_id": "SABnzbd_nzo_paused", "status": "Paused", "mbleft": "30"},
        ],
    )

    active = adapter.status(DownloadHandle("SABnzbd_nzo_active"))
    waiting = adapter.status(DownloadHandle("SABnzbd_nzo_waiting"))
    paused = adapter.status(DownloadHandle("SABnzbd_nzo_paused"))

    assert (active.state, active.message) == (
        DownloadState.DOWNLOADING,
        "client state: downloading",
    )
    assert (waiting.state, waiting.message) == (DownloadState.QUEUED, "client state: queued")
    assert (paused.state, paused.message) == (DownloadState.QUEUED, "client state: paused")


def test_sabnzbd_global_pause_queues_every_slot_but_a_forced_one(sabnzbd_state: str) -> None:
    """Upstream Sabnzbd.cs: ``sabQueue.Paused && Priority != Force`` is paused."""

    adapter = _sabnzbd(
        sabnzbd_state,
        paused=True,
        queue=[
            {"nzo_id": "SABnzbd_nzo_forced", "status": "Downloading", "priority": "Force"},
            {"nzo_id": "SABnzbd_nzo_normal", "status": "Queued", "priority": "Normal"},
        ],
    )

    forced = adapter.status(DownloadHandle("SABnzbd_nzo_forced"))
    normal = adapter.status(DownloadHandle("SABnzbd_nzo_normal"))

    assert forced.state is DownloadState.DOWNLOADING
    assert (normal.state, normal.message) == (DownloadState.QUEUED, "client state: paused")


@pytest.mark.parametrize(
    "client_state", ["Queued", "QuickCheck", "Verifying", "Repairing", "Extracting", "Moving"]
)
def test_sabnzbd_post_processing_in_history_is_still_downloading(
    sabnzbd_state: str, client_state: str
) -> None:
    """History lists post-processing jobs (api.py add_active_history); not a failure."""

    adapter = _sabnzbd(
        sabnzbd_state,
        history=[
            {"nzo_id": _NZO, "status": client_state, "bytes": 1000, "percentage": "100"},
        ],
    )

    status = adapter.status(DownloadHandle(_NZO))

    assert status.state is DownloadState.DOWNLOADING
    assert status.message == f"client state: {client_state.lower()}"
    assert status.telemetry is not None
    assert (status.telemetry.progress, status.telemetry.remaining_bytes) == (None, None)
    assert status.telemetry.total_bytes == 1000


def test_sabnzbd_reports_a_history_failure_with_the_reason_it_gave(sabnzbd_state: str) -> None:
    adapter = _sabnzbd(
        sabnzbd_state,
        history=[
            {"nzo_id": _NZO, "status": "Failed", "fail_message": "Unpack failed, write error"}
        ],
    )

    status = adapter.status(DownloadHandle(_NZO))

    assert status.state is DownloadState.FAILED
    assert status.message == "Unpack failed, write error"


def test_sabnzbd_treats_a_transfer_in_neither_collection_as_failed(sabnzbd_state: str) -> None:
    adapter = _sabnzbd(sabnzbd_state)

    status = adapter.status(DownloadHandle(_NZO))

    assert status.state is DownloadState.FAILED and status.missing
    assert status.message == "transfer is unknown to the client"


def test_sabnzbd_completion_without_a_visible_folder_reports_no_files(
    sabnzbd_state: str,
) -> None:
    adapter = _sabnzbd(
        sabnzbd_state,
        history=[{"nzo_id": _NZO, "status": "Completed", "storage": "/not/mounted/here"}],
    )

    status = adapter.status(DownloadHandle(_NZO))

    # Completed with nothing the host can see is not the same as failed; the
    # host's own import step is what refuses it.
    assert status.state is DownloadState.COMPLETED
    assert status.files == ()


def test_sabnzbd_reports_a_single_file_job_as_that_file(sabnzbd_state: str, tmp_path: Path) -> None:
    # A single-file job reports the file itself where a multi-file one reports
    # the folder, which a real SABnzbd does and the host has to handle.
    payload = tmp_path / "Example.Release.mkv"
    payload.write_bytes(b"x" * 32)
    adapter = _sabnzbd(
        sabnzbd_state,
        history=[{"nzo_id": _NZO, "status": "Completed", "storage": str(payload)}],
    )

    status = adapter.status(DownloadHandle(_NZO))

    assert status.state is DownloadState.COMPLETED
    assert status.files == (str(payload),)


def test_sabnzbd_lists_links_as_themselves_and_walks_into_none(
    sabnzbd_state: str, tmp_path: Path
) -> None:
    outside = tmp_path / "elsewhere"
    outside.mkdir()
    (outside / "other.mkv").write_bytes(b"not part of the job")
    job = tmp_path / "complete" / "Example.Release"
    (job / "CD1").mkdir(parents=True)
    (job / "CD1" / "01.mp3").write_bytes(b"chapter")
    (job / "02.mp3").symlink_to(tmp_path / "missing.mp3")
    (job / "03.mp3").symlink_to(outside / "other.mkv")
    (job / "CD2").symlink_to(outside)
    (job / "CD3").symlink_to(job)
    adapter = _sabnzbd(
        sabnzbd_state,
        history=[{"nzo_id": _NZO, "status": "Completed", "storage": str(job)}],
    )

    status = adapter.status(DownloadHandle(_NZO))

    names = ("02.mp3", "03.mp3", "CD1/01.mp3", "CD2", "CD3")
    assert status.files == tuple(str(job / name) for name in names)


@pytest.mark.parametrize("target", ["missing", "folder"])
def test_sabnzbd_storage_that_is_itself_a_link(
    sabnzbd_state: str, tmp_path: Path, target: str
) -> None:
    """The place SABnzbd names is the job's, however it is reached."""

    folder = tmp_path / "folder"
    folder.mkdir()
    (folder / "file.mkv").write_bytes(b"video")
    storage = tmp_path / "Example.Release"
    storage.symlink_to(tmp_path / target)
    adapter = _sabnzbd(
        sabnzbd_state,
        history=[{"nzo_id": _NZO, "status": "Completed", "storage": str(storage)}],
    )

    status = adapter.status(DownloadHandle(_NZO))

    listed = storage if target == "missing" else storage / "file.mkv"
    assert status.files == (str(listed),)


def test_sabnzbd_refuses_an_nzb_url_that_is_not_http(sabnzbd_state: str) -> None:
    adapter = _sabnzbd(sabnzbd_state)

    with pytest.raises(ReleaseFetchError, match="NZB download URL must be an http or https URL"):
        adapter.add(
            DownloadRequest(Release("Example.Release", "file:///etc/passwd", protocol="usenet"), "")
        )


def test_sabnzbd_rejection_of_an_nzb_is_an_error_not_a_handle(sabnzbd_state: str) -> None:
    adapter = _sabnzbd(sabnzbd_state, add_status=False)

    with pytest.raises(RuntimeError, match="SABnzbd rejected the NZB"):
        adapter.add(
            DownloadRequest(
                Release("Example.Release", f"{sabnzbd_state}/t/example.nzb", protocol="usenet"), ""
            )
        )


def test_sabnzbd_removal_asks_both_collections(sabnzbd_state: str) -> None:
    adapter = _sabnzbd(sabnzbd_state)

    adapter.remove(DownloadHandle(_NZO), delete_data=True)

    # A history read first finds a completed job's output, which del_files leaves.
    deletes = [call for call in _SabnzbdStateHandler.calls if call.get("name") == ["delete"]]
    assert [call["mode"] for call in deletes] == [["queue"], ["history"]]
    assert all(call["del_files"] == ["1"] for call in deletes)


def test_sabnzbd_says_when_its_category_is_not_there(
    sabnzbd_state: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """SABnzbd files an unknown category's jobs under its default without a word."""

    adapter, _ = discover_download_clients().activate(
        "org.solarr.sabnzbd",
        1,
        {"url": sabnzbd_state, "api_key": "controlled-secret", "category": "solarr"},
    )
    monkeypatch.setattr(_SabnzbdStateHandler, "categories", ["*", "tv"])
    missing = adapter.probe()
    assert (missing.ok, missing.message) == (
        False,
        "SABnzbd has no category solarr; add it there under Config → Categories",
    )
    monkeypatch.setattr(_SabnzbdStateHandler, "categories", ["*", "Solarr"])
    assert adapter.probe().ok
    # The version answers anyone; the categories are the first thing the key guards.
    monkeypatch.setattr(_SabnzbdStateHandler, "key_error", "API Key Incorrect")
    refused = adapter.probe()
    assert (refused.ok, refused.message) == (False, "SABnzbd refused the API key")
    monkeypatch.setattr(_SabnzbdStateHandler, "key_error", "")
    # A SABnzbd that cannot say is not a broken one.
    monkeypatch.setattr(_SabnzbdStateHandler, "categories", None)
    assert adapter.probe().ok


def test_sabnzbd_surfaces_an_api_key_rejection_as_a_failed_probe(sabnzbd_state: str) -> None:
    registry = discover_download_clients()
    adapter, _ = registry.activate(
        "org.solarr.sabnzbd", 1, {"url": sabnzbd_state, "api_key": "controlled-secret"}
    )
    _SabnzbdStateHandler.calls = []

    assert adapter.probe().ok
    rejected = registry.activate(
        "org.solarr.sabnzbd", 1, {"url": sabnzbd_state, "api_key": "wrong-key"}
    )[0].probe()

    assert not rejected.ok
    assert rejected.message == "download client probe failed"
    assert _SabnzbdStateHandler.calls[-1]["apikey"] == ["wrong-key"]


def test_sabnzbd_probe_verifies_api_key_even_when_category_is_blank(
    sabnzbd_state: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Real SABnzbd serves mode=version unauthenticated, so a blank category must
    still check get_cats."""

    class _OpenVersionHandler(QuietHandler):
        def do_GET(self) -> None:
            query = parse_qs(urlsplit(self.path).query)
            mode = (query.get("mode") or [""])[0]
            if mode == "version":
                self._json({"version": "4.3.3"})
            elif mode == "get_cats":
                if query.get("apikey") == ["http-401"]:
                    self._json({"error": "Unauthorized"}, status=401)
                elif query.get("apikey") != ["controlled-secret"]:
                    self._json({"status": False, "error": "API Key Incorrect"})
                else:
                    self._json({"categories": ["*"]})
            else:
                self.send_response(404)
                self.end_headers()

        def _json(self, payload: object, *, status: int = 200) -> None:
            body = json.dumps(payload).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    del sabnzbd_state, monkeypatch
    with serve(_OpenVersionHandler) as url:
        registry = discover_download_clients()
        valid, _ = registry.activate(
            "org.solarr.sabnzbd", 1, {"url": url, "api_key": "controlled-secret"}
        )
        assert valid.probe().ok
        bad_json, _ = registry.activate(
            "org.solarr.sabnzbd", 1, {"url": url, "api_key": "wrong-key"}
        )
        refused_json = bad_json.probe()
        assert (refused_json.ok, refused_json.message) == (False, "SABnzbd refused the API key")
        bad_http, _ = registry.activate(
            "org.solarr.sabnzbd", 1, {"url": url, "api_key": "http-401"}
        )
        refused_http = bad_http.probe()
        assert (refused_http.ok, refused_http.message) == (False, "SABnzbd refused the API key")

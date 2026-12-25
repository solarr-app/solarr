"""qBittorrent Web API v2 transport for the built-in DownloadClient adapter."""

from __future__ import annotations

import base64
import json
import math
import secrets
import time
from collections.abc import Callable, Mapping
from contextlib import suppress
from http import HTTPStatus
from typing import cast
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlencode, urlsplit
from urllib.request import Request

from solarr_plugin_api import (
    DownloadHandle,
    DownloadRequest,
    DownloadState,
    DownloadStatus,
    DownloadTelemetry,
    ProbeResult,
    ReleaseFetchError,
    deadline_remaining,
)

from ._bencode import BencodeError, info_hash
from ._http import (
    credential_urlopen,
    deadline_budget,
    deadline_urlopen,
    read_capped,
    read_response,
    require_http_url,
)

_MAX_TORRENT_BYTES = 32 * 1024 * 1024
#: How much of a bounded add fetching the torrent may use.
_FETCH_SHARE = 0.7
#: Well past a client holding tens of thousands of transfers.
_MAX_RESPONSE_BYTES = 64 * 1024 * 1024
_COMPLETED_STATES = frozenset(
    {"uploading", "stalledUP", "queuedUP", "forcedUP", "checkingUP", "pausedUP", "stoppedUP"}
)
_FAILED_STATES = frozenset({"error", "missingFiles"})
# Where qBittorrent puts a torrent it stopped at a share limit: pausedUP before
# 5.0, stoppedUP from 5.0, as upstream's QBittorrent.cs accepts both.
_STOPPED_SEEDING_STATES = frozenset({"pausedUP", "stoppedUP"})
# A torrent's share limit of -2 means "use the global preference".
_GLOBAL_LIMIT = -2.0
_QUEUED_STATES = frozenset({"queuedDL", "pausedDL", "stoppedDL", "allocating"})
# Upstream's QBittorrent.cs messages for a transfer that cannot progress for
# lack of sources (ADR-0064).
_STALLED_STATES = {
    "stalledDL": (DownloadState.DOWNLOADING, "The download is stalled with no connections"),
    "metaDL": (DownloadState.QUEUED, "qBittorrent is downloading metadata"),
    "forcedMetaDL": (DownloadState.QUEUED, "qBittorrent is downloading metadata"),
}


class QbittorrentClient:
    def __init__(self, configuration: Mapping[str, str]) -> None:
        self._url = require_http_url(configuration["url"].rstrip("/"), "qBittorrent URL")
        self._username = configuration["username"]
        self._password = configuration["password"]
        self._category = configuration.get("category", "")
        self._timeout = min(float(configuration.get("timeout", "10")), 30.0)
        self._sid: str | None = None

    def probe(self) -> ProbeResult:
        try:
            # ``_request`` logs in lazily and re-logs in on a 403.
            version = self._request("GET", "/api/v2/app/version").decode(errors="replace")
        except Exception:  # noqa: BLE001 -- an adapter probe is an error-containment boundary
            return ProbeResult(False, "download client probe failed")
        return ProbeResult(True, f"qBittorrent {version.strip()}")

    def add(self, request: DownloadRequest) -> DownloadHandle:
        return self._add(request)

    def add_with_timeout(self, request: DownloadRequest, timeout: float) -> DownloadHandle:
        with deadline_budget(timeout):
            return self._add(request)

    def _add(self, request: DownloadRequest) -> DownloadHandle:
        fields: dict[str, str] = {}
        category = request.category or self._category
        if category:
            fields["category"] = category
        artifact = self._fetch_torrent(request.release.download_url)
        if isinstance(artifact, str):
            transfer_hash = _magnet_info_hash(artifact)
            fields["urls"] = artifact
            body = urlencode(fields).encode()
            content_type = "application/x-www-form-urlencoded"
        else:
            try:
                transfer_hash = info_hash(artifact)
            except (BencodeError, RecursionError) as error:
                raise ReleaseFetchError("the link did not return a torrent file") from error
            body, content_type = _multipart(fields, "torrents", "release.torrent", artifact)
        try:
            response = self._request(
                "POST", "/api/v2/torrents/add", data=body, content_type=content_type
            )
        except HTTPError as error:
            # WebAPI 2.12+ answers 409 when the torrent is already in the
            # session; the transfer exists, so hand back its identity.
            if error.code == 409:
                return DownloadHandle(transfer_hash)
            # "'...' is not a valid torrent file": it parsed here but not there.
            if error.code == 415:
                raise ReleaseFetchError("qBittorrent found no valid torrent in the file") from error
            raise
        if not _add_accepted(response):
            raise RuntimeError("qBittorrent rejected the torrent")
        return DownloadHandle(transfer_hash)

    def status(self, handle: DownloadHandle) -> DownloadStatus:
        return self._status(handle, details=False)

    def inspect(self, handle: DownloadHandle) -> DownloadStatus:
        return self._status(handle, details=True)

    def _status(self, handle: DownloadHandle, *, details: bool) -> DownloadStatus:
        query = urlencode({"hashes": handle.id})
        raw: object = json.loads(self._request("GET", f"/api/v2/torrents/info?{query}"))
        if not isinstance(raw, list) or not raw:
            return DownloadStatus(
                handle, DownloadState.FAILED, "transfer is unknown to the client", missing=True
            )
        entry = cast(dict[str, object], cast(list[object], raw)[0])
        return self._entry_status(
            handle, entry, details=details, files=True, preferences=self._preference_reader()
        )

    def transfers(self) -> tuple[DownloadStatus, ...] | None:
        """Every torrent in the configured category, without their file lists.

        Without a category nothing marks a torrent as this host's, and the host
        may remove what it is given (ADR-0071).
        """

        if not self._category:
            return None
        query = urlencode({"category": self._category})
        raw: object = json.loads(self._request("GET", f"/api/v2/torrents/info?{query}"))
        if not isinstance(raw, list):
            raise TypeError("qBittorrent listed its torrents as something other than a list")
        preferences = self._preference_reader()
        listed: list[DownloadStatus] = []
        for value in cast(list[object], raw):
            if not isinstance(value, dict):
                continue
            entry = cast(dict[str, object], value)
            identity = entry.get("hash")
            if not isinstance(identity, str) or not identity:
                continue
            listed.append(
                self._entry_status(
                    DownloadHandle(identity),
                    entry,
                    details=False,
                    files=False,
                    preferences=preferences,
                )
            )
        return tuple(listed)

    def _entry_status(
        self,
        handle: DownloadHandle,
        entry: Mapping[str, object],
        *,
        details: bool,
        files: bool,
        preferences: Callable[[], Mapping[str, object] | None],
    ) -> DownloadStatus:
        state = str(entry.get("state", ""))
        progress = _progress(entry.get("progress"))
        complete = progress == 1.0 or state in _COMPLETED_STATES
        file_names: tuple[str, ...] = ()
        completed_files: tuple[str, ...] = ()
        if files and complete and state not in _FAILED_STATES:
            completed_names = self._file_names(handle)
            completed_files = _absolute_files(completed_names, str(entry.get("save_path", "")))
            if details:
                file_names = completed_names
        elif details:
            # Optional client detail.
            with suppress(Exception):
                file_names = self._file_names(handle)
        summary_trackers = _tracker_hosts((entry.get("tracker"),))
        tracker_hosts = self._tracker_hosts(handle) if details else summary_trackers
        if not tracker_hosts:
            tracker_hosts = summary_trackers
        selected_size = _integer(entry.get("size"))
        telemetry = DownloadTelemetry(
            name=_text(entry.get("name")),
            progress=progress,
            total_bytes=(
                selected_size if selected_size is not None else _integer(entry.get("total_size"))
            ),
            remaining_bytes=_integer(entry.get("amount_left")),
            download_speed=_integer(entry.get("dlspeed")),
            upload_speed=_integer(entry.get("upspeed")),
            eta_seconds=_eta(entry.get("eta")),
            seeds=_integer(entry.get("num_seeds")),
            peers=_integer(entry.get("num_leechs")),
            ratio=_number(entry.get("ratio")),
            tracker_hosts=tracker_hosts,
            file_names=file_names,
        )
        if state in _FAILED_STATES:
            return DownloadStatus(
                handle, DownloadState.FAILED, f"client state: {state}", telemetry=telemetry
            )
        if not complete and state in _STALLED_STATES:
            stalled_state, message = _STALLED_STATES[state]
            return DownloadStatus(handle, stalled_state, message, telemetry=telemetry, stalled=True)
        if not complete:
            queued = DownloadState.QUEUED if state in _QUEUED_STATES else DownloadState.DOWNLOADING
            return DownloadStatus(handle, queued, f"client state: {state}", telemetry=telemetry)
        return DownloadStatus(
            handle,
            DownloadState.COMPLETED,
            f"client state: {state}",
            completed_files,
            telemetry,
            seed_goal_met=self._seed_goal_met(entry, state, preferences),
        )

    def _seed_goal_met(
        self,
        entry: Mapping[str, object],
        state: str,
        preferences: Callable[[], Mapping[str, object] | None],
    ) -> bool | None:
        """Upstream's ``CanBeRemoved``: stopped by qBittorrent at a share limit it reached.

        The stopped state is required because the API does not expose every limit
        that may apply (QBittorrent.cs), and a running torrent is still seeding.
        Each limit is the torrent's own, or the global preference when the
        torrent's value is -2; -1 means none. Any one reached limit is enough.
        """

        if state not in _STOPPED_SEEDING_STATES:
            return False
        ratio = _signed(entry.get("ratio"))
        seeding_seconds = _signed(entry.get("seeding_time"))
        last_activity = _signed(entry.get("last_activity"))
        inactive_seconds = None if last_activity is None else self._now() - last_activity
        reached = (
            _limit_reached(
                entry.get("ratio_limit"),
                ratio,
                preferences,
                ("max_ratio_enabled", "max_ratio"),
                scale=1,
                ratio=True,
            ),
            _limit_reached(
                entry.get("seeding_time_limit"),
                seeding_seconds,
                preferences,
                ("max_seeding_time_enabled", "max_seeding_time"),
                scale=60,
            ),
            _limit_reached(
                entry.get("inactive_seeding_time_limit"),
                inactive_seconds,
                preferences,
                ("max_inactive_seeding_time_enabled", "max_inactive_seeding_time"),
                scale=60,
            ),
        )
        if True in reached:
            return True
        return None if None in reached else False

    def _preference_reader(self) -> Callable[[], Mapping[str, object] | None]:
        """Read the global share limits at most once per call, and only if needed."""

        read: list[Mapping[str, object] | None] = []

        def preferences() -> Mapping[str, object] | None:
            if not read:
                try:
                    raw: object = json.loads(self._request("GET", "/api/v2/app/preferences"))
                except Exception:  # noqa: BLE001 -- unread limits leave the goal unknown
                    raw = None
                read.append(cast(dict[str, object], raw) if isinstance(raw, dict) else None)
            return read[0]

        return preferences

    def _now(self) -> float:
        return time.time()

    def remove(self, handle: DownloadHandle, *, delete_data: bool) -> None:
        data = urlencode(
            {"hashes": handle.id, "deleteFiles": "true" if delete_data else "false"}
        ).encode()
        self._request(
            "POST",
            "/api/v2/torrents/delete",
            data=data,
            content_type="application/x-www-form-urlencoded",
        )

    def _file_names(self, handle: DownloadHandle) -> tuple[str, ...]:
        query = urlencode({"hash": handle.id})
        raw: object = json.loads(self._request("GET", f"/api/v2/torrents/files?{query}"))
        if not isinstance(raw, list):
            return ()
        names: list[str] = []
        for value in cast(list[object], raw):
            if isinstance(value, dict):
                name = cast(dict[str, object], value).get("name")
                if isinstance(name, str) and name:
                    names.append(name)
        return tuple(names)

    def _tracker_hosts(self, handle: DownloadHandle) -> tuple[str, ...]:
        query = urlencode({"hash": handle.id})
        try:
            raw: object = json.loads(self._request("GET", f"/api/v2/torrents/trackers?{query}"))
        except Exception:  # noqa: BLE001 -- optional client detail must not hide status
            return ()
        if not isinstance(raw, list):
            return ()
        return _tracker_hosts(
            tuple(
                cast(dict[str, object], value).get("url")
                for value in cast(list[object], raw)
                if isinstance(value, dict)
            )
        )

    def _fetch_torrent(self, url: str) -> bytes | str:
        """The torrent file or magnet link; any failure here is the release's, not the client's."""

        try:
            remaining = deadline_remaining()
            if remaining is None:
                return self._read_torrent(url)
            # Leave the client part of the call's time: a link that used it all
            # would end the call before it could say that the link was at fault.
            with deadline_budget(remaining * _FETCH_SHARE):
                return self._read_torrent(url)
        except ReleaseFetchError:
            raise
        except Exception as error:
            raise ReleaseFetchError(_fetch_reason(error)) from error

    def _read_torrent(self, url: str) -> bytes | str:
        scheme = urlsplit(url).scheme.casefold()
        if scheme == "magnet":
            return url
        if scheme not in ("http", "https"):
            raise ReleaseFetchError("the link must be a magnet, http or https URL")
        try:
            with deadline_urlopen(Request(url), timeout=self._timeout) as response:
                payload = read_response(response, limit=_MAX_TORRENT_BYTES)
        except HTTPError as error:
            location = error.headers.get("Location")
            if (
                error.code in (301, 302, 303, 307, 308)
                and location is not None
                and urlsplit(location).scheme.casefold() == "magnet"
            ):
                return location
            raise
        if len(payload) > _MAX_TORRENT_BYTES:
            raise ReleaseFetchError("the torrent file exceeds the accepted size")
        return payload

    def _login(self) -> None:
        data = urlencode({"username": self._username, "password": self._password}).encode()
        request = Request(
            f"{self._url}/api/v2/auth/login",
            data=data,
            method="POST",
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )
        with credential_urlopen(request, timeout=self._timeout) as response:
            # qBittorrent < 5.2 answers 200 "Ok."; 5.2+ answers 204 with an
            # empty body. Both carry the session in a *SID* cookie ("SID" or
            # "QBT_SID_<port>"); rejected credentials answer "Fails." or 401.
            body = read_response(response, limit=1024).strip().lower()
            if body not in (b"", b"ok."):
                raise PermissionError("qBittorrent rejected the credentials")
            for header, value in response.getheaders():
                cookie = value.split(";", 1)[0]
                name, separator, remainder = cookie.partition("=")
                if (
                    header.lower() == "set-cookie"
                    and separator
                    and remainder
                    and "sid" in name.lower()
                ):
                    self._sid = cookie
                    return
        raise PermissionError("qBittorrent did not issue a session cookie")

    def _request(
        self,
        method: str,
        path: str,
        data: bytes | None = None,
        content_type: str | None = None,
    ) -> bytes:
        if self._sid is None:
            self._login()
        for attempt in (0, 1):
            headers: dict[str, str] = {}
            if self._sid is not None:
                headers["Cookie"] = self._sid
            if content_type is not None:
                headers["Content-Type"] = content_type
            request = Request(f"{self._url}{path}", data=data, method=method, headers=headers)
            try:
                with credential_urlopen(request, timeout=self._timeout) as response:
                    return read_capped(response, limit=_MAX_RESPONSE_BYTES, source="qBittorrent")
            except HTTPError as error:
                if error.code == 403 and attempt == 0:
                    self._login()
                    continue
                raise
        raise RuntimeError("unreachable")  # pragma: no cover


def _fetch_reason(error: Exception) -> str:
    """Why a download link failed, in words that cannot quote the link.

    ``http.client`` and redirect errors repeat the path or the target, which may
    carry a passkey without looking like a URL, so only known-safe text is used.
    """

    if isinstance(error, HTTPError):
        try:
            return f"HTTP {error.code} {HTTPStatus(error.code).phrase}"
        except ValueError:
            return f"HTTP {error.code}"
    cause = error.reason if isinstance(error, URLError) else error
    if isinstance(cause, TimeoutError):
        return "the link did not answer in time"
    if isinstance(cause, OSError) and cause.strerror:
        return cause.strerror
    return type(cause).__name__ if isinstance(cause, Exception) else "the link could not be opened"


def _add_accepted(payload: bytes) -> bool:
    """Whether a ``torrents/add`` response reports acceptance.

    qBittorrent < 5.2 answers the literal ``Ok.``; WebAPI 2.12+ answers a
    JSON accounting object whose ``failure_count`` must be zero with at
    least one added or pending torrent.
    """

    text = payload.strip()
    if text.lower() == b"ok.":
        return True
    try:
        decoded: object = json.loads(text)
    except (json.JSONDecodeError, UnicodeDecodeError):
        return False
    if not isinstance(decoded, dict):
        return False
    counts = cast(dict[str, object], decoded)

    def count(name: str) -> int:
        value = counts.get(name)
        return value if isinstance(value, int) else 0

    return count("failure_count") == 0 and (count("success_count") + count("pending_count")) > 0


def _text(value: object) -> str | None:
    return value if isinstance(value, str) and value else None


def _number(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    result = float(value)
    return result if math.isfinite(result) and result >= 0 else None


def _progress(value: object) -> float | None:
    result = _number(value)
    return result if result is not None and result <= 1 else None


def _integer(value: object) -> int | None:
    result = _number(value)
    if result is None or not result.is_integer():
        return None
    return int(result)


def _eta(value: object) -> int | None:
    result = _integer(value)
    # qBittorrent uses 100 days as its unknown/infinite ETA sentinel.
    return result if result is not None and result < 8_640_000 else None


def _signed(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    result = float(value)
    return result if math.isfinite(result) else None


def _limit_reached(
    limit_value: object,
    measured: float | None,
    preferences: Callable[[], Mapping[str, object] | None],
    global_keys: tuple[str, str],
    *,
    scale: float,
    ratio: bool = False,
) -> bool | None:
    """Whether one share limit is reached; ``None`` when it cannot be read.

    ``limit_value`` is the torrent's own: -2 defers to the global preference,
    which applies only while enabled, and -1 (or any other negative) is no limit.
    A field the client does not send is a limit that version does not have, as the
    inactive-seeding limit before qBittorrent 4.6.

    A ratio is compared as upstream's QBittorrent.cs does: within 0.001 of the
    torrent's own limit, or rounded to two places against the global one.
    """

    if limit_value is None:
        return False
    limit = _signed(limit_value)
    if limit is None:
        return None
    own = limit != _GLOBAL_LIMIT
    if not own:
        settings = preferences()
        if settings is None:
            return None
        enabled_key, value_key = global_keys
        if settings.get(enabled_key) is not True:
            return False
        limit = _signed(settings.get(value_key))
        if limit is None:
            return None
    if limit < 0:
        return False
    if measured is None:
        return None
    if ratio:
        return measured >= limit - 0.001 if own else round(measured, 2) >= limit
    return measured >= limit * scale


def _absolute_files(names: tuple[str, ...], save_path: str) -> tuple[str, ...]:
    prefix = save_path.rstrip("/")
    return tuple(f"{prefix}/{name}" for name in names)


def _tracker_hosts(values: tuple[object, ...]) -> tuple[str, ...]:
    hosts: list[str] = []
    for value in values:
        if not isinstance(value, str):
            continue
        try:
            host = urlsplit(value).hostname
        except ValueError:
            continue
        if host and host not in hosts:
            hosts.append(host)
    return tuple(hosts)


def _magnet_info_hash(uri: str) -> str:
    for topic in parse_qs(urlsplit(uri).query).get("xt", ()):
        prefix = "urn:btih:"
        if not topic.casefold().startswith(prefix):
            continue
        value = topic[len(prefix) :]
        if len(value) == 40:
            try:
                bytes.fromhex(value)
            except ValueError:
                continue
            return value.casefold()
        if len(value) == 32:
            try:
                return base64.b32decode(value.upper()).hex()
            except ValueError:
                continue
    raise ReleaseFetchError("the magnet URI has no valid BitTorrent v1 info hash")


def _multipart(
    fields: Mapping[str, str], file_field: str, file_name: str, file_content: bytes
) -> tuple[bytes, str]:
    boundary = f"----solarr{secrets.token_hex(16)}"
    parts: list[bytes] = []
    for name, value in fields.items():
        parts.append(
            (
                f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'
            ).encode()
        )
    parts.append(
        (
            f"--{boundary}\r\n"
            f'Content-Disposition: form-data; name="{file_field}"; filename="{file_name}"\r\n'
            "Content-Type: application/x-bittorrent\r\n\r\n"
        ).encode()
        + file_content
        + b"\r\n"
    )
    parts.append(f"--{boundary}--\r\n".encode())
    return b"".join(parts), f"multipart/form-data; boundary={boundary}"

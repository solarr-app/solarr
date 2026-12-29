"""SABnzbd JSON API transport for the built-in usenet DownloadClient adapter.

SABnzbd splits a transfer's life across two collections: the queue while it is
being fetched, verified, repaired, and unpacked, and the history once it is
finished or failed. Both are consulted, queue first, because an nzo id that has
left the queue has not necessarily reached a terminal state yet.

Where a torrent client reports the files it holds, SABnzbd reports where the
finished job ended up — the unpacked folder for a multi-file job, the file
itself for a single-file one — so the adapter enumerates whichever it is
rather than handing the host a path it would have to guess about.
"""

from __future__ import annotations

import json
import logging
import math
import shutil
from collections.abc import Iterator, Mapping
from dataclasses import replace
from pathlib import Path
from typing import cast
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request

from solarr_plugin_api import (
    DownloadHandle,
    DownloadRequest,
    DownloadState,
    DownloadStatus,
    DownloadTelemetry,
    ProbeResult,
    ReleaseFetchError,
)

from ._http import credential_urlopen, deadline_budget, read_capped, require_http_url

logger = logging.getLogger(__name__)

#: Well past a queue or history page of thousands of jobs.
_MAX_RESPONSE_BYTES = 64 * 1024 * 1024

_QUEUED_STATES = frozenset({"queued", "paused", "grabbing", "fetching", "propagating"})
_FAILED_STATES = frozenset({"failed"})
# SABnzbd's post-processing statuses (sabnzbd/constants.py Status), seen in
# history while a job is verified, repaired, unpacked, moved or scripted.
_POST_PROCESSING_STATES = frozenset(
    {
        "queued",
        "quickcheck",
        "verifying",
        "repairing",
        "fetching",
        "extracting",
        "moving",
        "running",
    }
)


class SabnzbdClient:
    def __init__(self, configuration: Mapping[str, str]) -> None:
        self._url = require_http_url(configuration["url"].rstrip("/"), "SABnzbd URL")
        self._api_key = configuration["api_key"]
        self._category = configuration.get("category", "")
        self._timeout = min(float(configuration.get("timeout", "10")), 30.0)

    def probe(self) -> ProbeResult:
        try:
            payload = self._call({"mode": "version"})
        except Exception:  # noqa: BLE001 -- an adapter probe is an error-containment boundary
            return ProbeResult(False, "download client probe failed")
        version = payload.get("version")
        if not isinstance(version, str):
            return ProbeResult(False, "SABnzbd did not report a version")
        try:
            categories = self._read_categories()
        except PermissionError as error:
            return ProbeResult(False, str(error))
        if (
            self._category
            and categories is not None
            and self._category.casefold() not in {name.casefold() for name in categories}
        ):
            # SABnzbd files a job under its default category without a word when
            # it does not know the one asked for, as upstream's test says too.
            return ProbeResult(
                False,
                f"SABnzbd has no category {self._category}; add it there under Config → Categories",
            )
        return ProbeResult(True, f"SABnzbd {version}")

    def _read_categories(self) -> list[str] | None:
        """Read categories to verify the API key even when category is blank."""

        try:
            listed = self._call({"mode": "get_cats"}).get("categories")
        except RuntimeError as error:
            # The version answers anyone; this is the first call the key guards.
            if "api key" in str(error).casefold():
                raise PermissionError("SABnzbd refused the API key") from None
            return None
        except HTTPError as error:
            if error.code in (401, 403):
                raise PermissionError("SABnzbd refused the API key") from None
            return None
        except Exception:  # noqa: BLE001 -- an adapter probe is an error-containment boundary
            return None
        if not isinstance(listed, list):
            return None
        return [name for name in cast(list[object], listed) if isinstance(name, str)]

    def add(self, request: DownloadRequest) -> DownloadHandle:
        return self._add(request)

    def add_with_timeout(self, request: DownloadRequest, timeout: float) -> DownloadHandle:
        with deadline_budget(timeout):
            return self._add(request)

    def _add(self, request: DownloadRequest) -> DownloadHandle:
        try:
            require_http_url(request.release.download_url, "NZB download URL")
        except ValueError as error:
            # Nothing reached SABnzbd: the release's link is at fault.
            raise ReleaseFetchError("NZB download URL must be an http or https URL") from error
        parameters = {
            "mode": "addurl",
            "name": request.release.download_url,
            "nzbname": request.release.title,
        }
        category = request.category or self._category
        if category:
            parameters["cat"] = category
        payload = self._call(parameters)
        if payload.get("status") is not True:
            raise RuntimeError("SABnzbd rejected the NZB")
        identifiers = payload.get("nzo_ids")
        if not isinstance(identifiers, list) or not identifiers:
            raise RuntimeError("SABnzbd accepted the NZB without naming a transfer")
        identity = cast(list[object], identifiers)[0]
        if not isinstance(identity, str) or not identity:
            raise RuntimeError("SABnzbd named the transfer with something other than an id")
        return DownloadHandle(identity)

    def status(self, handle: DownloadHandle) -> DownloadStatus:
        queue = self._call({"mode": "queue"})
        queued = self._slot(queue, "queue", handle.id)
        if queued is not None:
            return _queue_status(queue, queued, handle)
        finished = self._slot(self._call({"mode": "history"}), "history", handle.id)
        if finished is None:
            return DownloadStatus(
                handle, DownloadState.FAILED, "transfer is unknown to the client", missing=True
            )
        return _history_status(finished, handle, files=True)

    def transfers(self) -> tuple[DownloadStatus, ...] | None:
        """Every job in the configured category, queue first, without their files.

        Filtered here rather than by SABnzbd, as upstream's Sabnzbd.cs does. Without
        a category nothing marks a job as this host's (ADR-0071).
        """

        if not self._category:
            return None
        listed: list[DownloadStatus] = []
        queue = self._call({"mode": "queue"})
        for slot in self._slots(queue, "queue"):
            if (handle := self._own(slot, "cat")) is not None:
                listed.append(_queue_status(queue, slot, handle))
        for slot in self._slots(self._call({"mode": "history"}), "history"):
            if (handle := self._own(slot, "category")) is not None:
                listed.append(_history_status(slot, handle, files=False))
        return tuple(listed)

    def _own(self, slot: Mapping[str, object], field: str) -> DownloadHandle | None:
        """The job's handle when it is in this client's category, else None."""

        category = slot.get(field)
        identity = slot.get("nzo_id")
        if not isinstance(category, str) or category.casefold() != self._category.casefold():
            return None
        return DownloadHandle(identity) if isinstance(identity, str) and identity else None

    def inspect(self, handle: DownloadHandle) -> DownloadStatus:
        status = self.status(handle)
        if status.telemetry is None:
            return status
        if status.state is DownloadState.COMPLETED:
            names = tuple(Path(path).name for path in status.files)
        elif status.state in (DownloadState.QUEUED, DownloadState.DOWNLOADING):
            names = self._active_file_names(handle)
        else:
            return status
        if not names:
            return status
        return replace(status, telemetry=replace(status.telemetry, file_names=names))

    def remove(self, handle: DownloadHandle, *, delete_data: bool) -> None:
        """Drop the transfer from wherever it currently lives.

        Both collections are asked because a transfer that finished between the
        caller's last status and this call is no longer in the queue, and
        removing "the one that is there" is the only outcome a caller wants.
        """

        output: Path | None = None
        if delete_data:
            finished = self._slot(self._call({"mode": "history"}), "history", handle.id)
            if finished is not None and str(finished.get("status", "")).lower() == "completed":
                # Resolved, and refused if unsafe, before SABnzbd forgets the job.
                output = _job_output(finished)
        deleted = "1" if delete_data else "0"
        for mode in ("queue", "history"):
            self._call({"mode": mode, "name": "delete", "value": handle.id, "del_files": deleted})
        if output is not None:
            # ``del_files`` removes a failed job's files, not a completed job's
            # output; upstream's Sabnzbd.cs deletes that itself (DeleteItemData),
            # and, as there, a failure now only leaves files behind.
            try:
                _delete_output(output)
            except OSError as error:
                logger.warning(
                    "could not delete the output of SABnzbd job %s: %s", handle.id, error
                )

    @staticmethod
    def _slots(payload: Mapping[str, object], collection: str) -> Iterator[Mapping[str, object]]:
        container = payload.get(collection)
        if not isinstance(container, dict):
            return
        slots = cast(dict[str, object], container).get("slots")
        if not isinstance(slots, list):
            return
        for entry in cast(list[object], slots):
            if isinstance(entry, dict):
                yield cast(dict[str, object], entry)

    @classmethod
    def _slot(
        cls, payload: Mapping[str, object], collection: str, identity: str
    ) -> Mapping[str, object] | None:
        return next(
            (slot for slot in cls._slots(payload, collection) if slot.get("nzo_id") == identity),
            None,
        )

    def _call(self, parameters: Mapping[str, str]) -> Mapping[str, object]:
        query = urlencode({**parameters, "output": "json", "apikey": self._api_key})
        request = Request(f"{self._url}/api?{query}", method="GET")
        with credential_urlopen(request, timeout=self._timeout) as raw:
            body = read_capped(raw, limit=_MAX_RESPONSE_BYTES, source="SABnzbd")
        decoded: object = json.loads(body)
        if not isinstance(decoded, dict):
            raise TypeError("SABnzbd answered with something other than an object")
        payload = cast(dict[str, object], decoded)
        error = payload.get("error")
        if isinstance(error, str) and error:
            raise RuntimeError(f"SABnzbd reported: {error}")
        return payload

    def _active_file_names(self, handle: DownloadHandle) -> tuple[str, ...]:
        try:
            payload = self._call({"mode": "get_files", "value": handle.id})
        except Exception:  # noqa: BLE001 -- optional client detail must not hide status
            return ()
        files = payload.get("files")
        if not isinstance(files, list):
            return ()
        names: list[str] = []
        for value in cast(list[object], files):
            if not isinstance(value, dict):
                continue
            name = cast(dict[str, object], value).get("filename")
            if isinstance(name, str) and name:
                names.append(name)
        return tuple(names)


def _queue_status(
    queue: Mapping[str, object], slot: Mapping[str, object], handle: DownloadHandle
) -> DownloadStatus:
    state = str(slot.get("status", "")).lower()
    telemetry = _telemetry(slot)
    if state in _FAILED_STATES:
        return DownloadStatus(
            handle, DownloadState.FAILED, f"client state: {state}", telemetry=telemetry
        )
    resolved, state = _queue_state(queue, slot, state)
    return DownloadStatus(handle, resolved, f"client state: {state}", telemetry=telemetry)


def _history_status(
    slot: Mapping[str, object], handle: DownloadHandle, *, files: bool
) -> DownloadStatus:
    state = str(slot.get("status", "")).lower()
    telemetry = _telemetry(slot)
    if state in _POST_PROCESSING_STATES:
        # History lists jobs still being verified, repaired, unpacked or
        # waiting for that at its top (sabnzbd/api.py add_active_history);
        # upstream's Sabnzbd.cs reports them downloading. Post-processing
        # moves no download bytes, so no download progress is reported
        # for the stall rule to read (ADR-0064).
        return DownloadStatus(
            handle,
            DownloadState.DOWNLOADING,
            f"client state: {state}",
            telemetry=replace(telemetry, progress=None, remaining_bytes=None),
        )
    if state != "completed":
        message = slot.get("fail_message")
        detail = message if isinstance(message, str) and message else f"client state: {state}"
        return DownloadStatus(handle, DownloadState.FAILED, detail, telemetry=telemetry)
    storage = slot.get("storage")
    storage_path = storage if isinstance(storage, str) else ""
    return DownloadStatus(
        handle,
        DownloadState.COMPLETED,
        f"client state: {state}",
        _contents(storage_path) if files else (),
        telemetry,
        # Usenet has nothing to seed: a completed job is one the client is done with.
        seed_goal_met=True,
    )


def _queue_state(
    queue: Mapping[str, object], slot: Mapping[str, object], state: str
) -> tuple[DownloadState, str]:
    """One queue slot's contract state, and the client state that explains it.

    SABnzbd rewrites every running slot's status to ``Downloading`` while the
    downloader is not paused, including jobs still waiting behind the active
    one (sabnzbd/api.py build_queue), so a ``Downloading`` slot after another
    ``Downloading`` one is waiting its turn. A global pause leaves each slot's
    own status in place, so the queue-level ``paused`` flag pauses every slot
    but a forced one, as upstream's Sabnzbd.cs reads it.
    """

    container = queue.get("queue")
    info: dict[str, object] = (
        cast(dict[str, object], container) if isinstance(container, dict) else {}
    )
    if info.get("paused") is True and slot.get("priority") != "Force":
        return DownloadState.QUEUED, "paused"
    if state in _QUEUED_STATES:
        return DownloadState.QUEUED, state
    if state == "downloading":
        slots = info.get("slots")
        for entry in cast(list[object], slots) if isinstance(slots, list) else ():
            if entry is slot:
                break
            if (
                isinstance(entry, dict)
                and str(cast(dict[str, object], entry).get("status", "")).lower() == "downloading"
            ):
                return DownloadState.QUEUED, "queued"
    return DownloadState.DOWNLOADING, state


def _job_output(slot: Mapping[str, object]) -> Path | None:
    """The completed job's own output, or None when it has none of its own.

    As upstream's Sabnzbd.cs reads history: a file inside a folder named after
    the job means that folder, and any other file is the job's single file. A
    folder not named after the job is one SABnzbd's sorting shares between
    jobs (``Show/Season 1``), so it is left alone. A path that is not absolute,
    or is a filesystem root, is refused before anything is removed.
    """

    value = slot.get("storage")
    if not isinstance(value, str) or not value:
        return None
    storage = Path(value)
    if not storage.is_absolute() or storage.parent == storage:
        raise ValueError(f"refusing to delete job output at {storage}")
    name = slot.get("name")
    if storage.is_dir() and not storage.is_symlink():
        return storage if storage.name == name else None
    if storage.parent.name == name and storage.parent.parent != storage.parent:
        return storage.parent
    return storage


def _delete_output(storage: Path) -> None:
    """A completed job's output, folder or file, as upstream's DeleteItemData does."""

    if storage.is_dir() and not storage.is_symlink():
        shutil.rmtree(storage)
    elif storage.exists() or storage.is_symlink():
        storage.unlink()


def _contents(storage: str) -> tuple[str, ...]:
    """Every file the finished job holds, or nothing if it is not visible.

    SABnzbd reports whatever the job ended up as: the unpacked folder for a
    multi-file job, and the file itself for a single-file one. Both are the
    same answer to the host's only question — which files are there — so both
    are enumerated rather than one being treated as the shape.

    A link inside the job is listed as itself, whatever it points to and also
    when that is missing, and a linked folder is not walked into: its files are
    not the job's. What a link means for an import is the host's to say.
    """

    if not storage:
        return ()
    root = Path(storage)
    if root.is_file() or (root.is_symlink() and not root.exists()):
        return (str(root),)
    if not root.is_dir():
        return ()

    def walk(current: Path) -> Iterator[Path]:
        for entry in sorted(current.iterdir()):
            if entry.is_symlink():
                yield entry
            elif entry.is_dir():
                yield from walk(entry)
            elif entry.is_file():
                yield entry

    return tuple(str(path) for path in walk(root))


def _telemetry(slot: Mapping[str, object]) -> DownloadTelemetry:
    progress = _percentage(slot.get("percentage"))
    total_bytes = _megabytes(slot.get("mb"))
    if total_bytes is None:
        total_bytes = _bytes(slot.get("bytes"))
    remaining_bytes = _megabytes(slot.get("mbleft"))
    eta_seconds = _duration(slot.get("timeleft"))
    if eta_seconds == 0 and remaining_bytes is not None and remaining_bytes > 0:
        eta_seconds = None
    return DownloadTelemetry(
        name=_text(slot.get("filename")),
        progress=progress,
        total_bytes=total_bytes,
        remaining_bytes=remaining_bytes,
        eta_seconds=eta_seconds,
    )


def _text(value: object) -> str | None:
    return value if isinstance(value, str) and value else None


def _finite_number(value: object) -> float | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        result = float(value)
    elif isinstance(value, str):
        try:
            result = float(value.strip())
        except ValueError:
            return None
    else:
        return None
    return result if math.isfinite(result) and result >= 0 else None


def _percentage(value: object) -> float | None:
    result = _finite_number(value)
    if result is None or result > 100:
        return None
    return result / 100


def _megabytes(value: object) -> int | None:
    result = _finite_number(value)
    return round(result * 1024 * 1024) if result is not None else None


def _bytes(value: object) -> int | None:
    result = _finite_number(value)
    return round(result) if result is not None else None


def _duration(value: object) -> int | None:
    if not isinstance(value, str):
        return None
    parts = value.strip().split(":")
    if len(parts) != 3:
        return None
    try:
        hours, minutes, seconds = (int(part) for part in parts)
    except ValueError:
        return None
    if hours < 0 or not 0 <= minutes < 60 or not 0 <= seconds < 60:
        return None
    return hours * 3600 + minutes * 60 + seconds

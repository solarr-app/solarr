"""Stalled download handling: the stall clock and its opt-in auto-fail (ADR-0064).

The download monitor reports every status poll of a grabbed transfer here. A
transfer that moved no bytes since the previous poll keeps its clock running,
whether the client flags it stalled or it simply did not move; any progress,
transition or failed poll restarts it. The clock is monotonic and in memory:
a restart forgets it, so a stall is measured from the first poll after
start-up and nothing is persisted.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable, Collection, Mapping, Sequence
from contextlib import AbstractContextManager
from dataclasses import dataclass
from threading import Lock
from typing import Protocol

from solarr.acquisition.blocklist import BlockOutcome
from solarr.log_text import strip_urls
from solarr.queue import AcquisitionRecord
from solarr.system.diagnostics import SettingValues
from solarr_plugin_api import DownloadState, DownloadStatus

__all__ = [
    "StallClock",
    "StalledDownloadConfiguration",
    "StalledDownloadSettings",
    "StalledDownloads",
]

logger = logging.getLogger(__name__)

ENABLED_SETTING = "stalled_downloads.enabled"
TIMEOUT_SETTING = "stalled_downloads.timeout_minutes"

DEFAULT_TIMEOUT_MINUTES = 60
TIMEOUT_MINUTES_RANGE = (15, 1440)

_ACTIVE = frozenset({DownloadState.QUEUED, DownloadState.DOWNLOADING})


@dataclass(frozen=True, slots=True)
class StalledDownloadConfiguration:
    enabled: bool
    timeout_minutes: int


class StalledDownloadSettings:
    """Saved stalled-download settings; an unsaved or unreadable value is its default."""

    def __init__(self, settings: SettingValues) -> None:
        self._settings = settings

    def current(self) -> StalledDownloadConfiguration:
        saved = self._settings.get(TIMEOUT_SETTING)
        try:
            timeout = int(saved) if saved is not None else DEFAULT_TIMEOUT_MINUTES
        except ValueError:
            timeout = DEFAULT_TIMEOUT_MINUTES
        low, high = TIMEOUT_MINUTES_RANGE
        return StalledDownloadConfiguration(
            self._settings.get(ENABLED_SETTING) == "true",
            timeout if low <= timeout <= high else DEFAULT_TIMEOUT_MINUTES,
        )

    def update(self, configuration: StalledDownloadConfiguration) -> StalledDownloadConfiguration:
        low, high = TIMEOUT_MINUTES_RANGE
        if not low <= configuration.timeout_minutes <= high:
            raise ValueError(f"stalled download timeout must be between {low} and {high} minutes")
        self._settings.set(ENABLED_SETTING, "true" if configuration.enabled else "false")
        self._settings.set(TIMEOUT_SETTING, str(configuration.timeout_minutes))
        logger.info(
            "stalled download handling %s: fail after %d min",
            "on" if configuration.enabled else "off",
            configuration.timeout_minutes,
        )
        return configuration


@dataclass(frozen=True, slots=True)
class StallEntry:
    """One watched transfer: since when it has not moved, and what was last seen."""

    since: float
    client: str
    handle: str
    state: DownloadState | None
    stalled: bool
    remaining_bytes: int | None
    progress: float | None
    #: The last poll showed no movement (the clock kept running).
    idle: bool
    #: The last poll showed bytes or progress moving forward.
    moving: bool


class StallClock:
    """When each grabbed transfer last made progress, by acquisition id."""

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._lock = Lock()
        self._entries: dict[str, StallEntry] = {}

    def observe(self, record: AcquisitionRecord, observed: DownloadStatus | Exception) -> None:
        """Record one status poll of a grabbed transfer."""

        if record.download_client is None or record.handle is None:
            return
        now = self._clock()
        status = observed if isinstance(observed, DownloadStatus) else None
        active = status is not None and status.state in _ACTIVE
        telemetry = None if status is None else status.telemetry
        current = StallEntry(
            since=now,
            client=record.download_client,
            handle=record.handle,
            state=None if status is None else status.state,
            # A stall qualifies only a queued or downloading transfer.
            stalled=active and status is not None and status.stalled,
            remaining_bytes=None if telemetry is None else telemetry.remaining_bytes,
            progress=None if telemetry is None else telemetry.progress,
            idle=False,
            moving=False,
        )
        with self._lock:
            previous = self._entries.get(record.id)
            moved = None if previous is None else _moved(previous, current)
            keeps = previous is not None and active and _keeps(previous, current, moved)
            self._entries[record.id] = StallEntry(
                since=previous.since if keeps and previous is not None else now,
                client=current.client,
                handle=current.handle,
                state=current.state,
                stalled=current.stalled,
                remaining_bytes=current.remaining_bytes,
                progress=current.progress,
                idle=keeps,
                moving=moved is True,
            )

    def entry(self, acquisition_id: str) -> StallEntry | None:
        with self._lock:
            return self._entries.get(acquisition_id)

    def progress(self, acquisition_id: str) -> float | None:
        """Last observed transfer progress (0..1) for ``acquisition_id``, or None."""

        entry = self.entry(acquisition_id)
        return None if entry is None else entry.progress

    def stalled_for(self, acquisition_id: str) -> float | None:
        """Seconds since the transfer last progressed; None when never observed."""

        entry = self.entry(acquisition_id)
        return None if entry is None else self._clock() - entry.since

    def retain(self, acquisition_ids: Collection[str]) -> None:
        """Forget every clock but these: a settled or removed record has none."""

        with self._lock:
            for acquisition_id in self._entries.keys() - set(acquisition_ids):
                del self._entries[acquisition_id]

    def forget(self, acquisition_id: str) -> None:
        with self._lock:
            self._entries.pop(acquisition_id, None)


def _moved(previous: StallEntry, current: StallEntry) -> bool | None:
    """Whether the transfer moved forward; None when nothing comparable was reported."""

    if current.remaining_bytes is not None and previous.remaining_bytes is not None:
        return current.remaining_bytes < previous.remaining_bytes
    if current.progress is not None and previous.progress is not None:
        return current.progress > previous.progress
    return None


def _keeps(previous: StallEntry, current: StallEntry, moved: bool | None) -> bool:
    """Whether this poll leaves the clock running; the caller checked the state is active."""

    if (previous.client, previous.handle, previous.state) != (
        current.client,
        current.handle,
        current.state,
    ):
        # Another transfer, or a transition such as resolved metadata starting
        # to download: the new phase gets the whole timeout.
        return False
    if previous.stalled and not current.stalled:
        return False
    if moved:
        # Bytes beat the flag: qBittorrent's stalledDL is a zero rate at that
        # instant, which a bursty transfer can show at every poll.
        return False
    if current.stalled:
        return True
    if current.state is DownloadState.QUEUED:
        return False
    # Nothing measurable is no evidence of a stall, so no clock to run.
    return moved is False


class StallBlocklist(Protocol):
    def block_acquisitions(
        self,
        acquisition_ids: Sequence[str],
        *,
        reason: str = "",
        remove: bool = False,
        delete_data: bool = False,
        search: bool = False,
        category: str = "",
    ) -> tuple[BlockOutcome, ...]: ...


class StallTransfers(Protocol):
    def transfer_held(
        self, acquisition_id: str, client: str, handle: str
    ) -> AbstractContextManager[bool]: ...


class StalledDownloads:
    """Fail grabbed transfers whose stall clock outlived the saved timeout."""

    def __init__(
        self,
        settings: StalledDownloadSettings,
        blocklist: StallBlocklist,
        transfers: StallTransfers,
        clock: StallClock | None = None,
        unfinished: Callable[[str], bool] = lambda _acquisition_id: False,
        searched: Callable[[str], bool] = lambda _acquisition_id: True,
    ) -> None:
        """``unfinished`` says whether a download's import is unfinished, and
        ``searched`` whether a replacement may be looked for.
        """

        self._unfinished = unfinished
        self._searched = searched
        self._settings = settings
        self._blocklist = blocklist
        self._transfers = transfers
        self.clock = clock if clock is not None else StallClock()
        self._held: set[str] = set()

    def observe(self, record: AcquisitionRecord, observed: DownloadStatus | Exception) -> None:
        self.clock.observe(record, observed)

    def settle(self, grabbed: Mapping[str, str]) -> None:
        """One monitor pass over the still-grabbed transfers, id to title.

        Clocks of anything else are forgotten. While the setting is off every
        clock is, so turning it on measures from the next poll rather than
        failing stalls that were only being displayed. With it on, each
        transfer stalled past the timeout is blocklisted, removed with its
        partial data and searched again, the manual *Mark as failed* path,
        unless every watched transfer on its client is stalled.
        """

        configuration = self._settings.current()
        if not configuration.enabled:
            self.clock.retain(())
            self._held.clear()
            return
        self.clock.retain(grabbed)
        entries = {
            acquisition_id: entry
            for acquisition_id in grabbed
            if (entry := self.clock.entry(acquisition_id)) is not None
        }
        limit = configuration.timeout_minutes * 60
        reason = f"Stalled: no progress for {configuration.timeout_minutes} minutes"
        held: set[str] = set()
        for acquisition_id, entry in entries.items():
            elapsed = self.clock.stalled_for(acquisition_id)
            if elapsed is None or elapsed < limit:
                continue
            if _outage(entry.client, entries.values()):
                held.add(entry.client)
                continue
            self._fail(acquisition_id, entry, grabbed[acquisition_id], reason)
        for client in held - self._held:
            # Once per outage, not once a minute.
            logger.warning(
                "every download on client %s is stalled; holding stalled download handling"
                " while a connectivity outage is suspected",
                client,
            )
        self._held = held

    def _fail(self, acquisition_id: str, entry: StallEntry, title: str, reason: str) -> None:
        self.clock.forget(acquisition_id)
        with self._transfers.transfer_held(acquisition_id, entry.client, entry.handle) as same:
            if not same:
                # Imported, removed or regrabbed since the poll: not this stall.
                return
            if self._unfinished(acquisition_id):
                # Failing it would drop an import only a person may give up on.
                return
            logger.warning("download stalled for %s: %s", title, reason)
            search = self._searched(acquisition_id)
            if not search:
                logger.info(
                    "no replacement is searched for %s: its media kind is turned off", title
                )
            outcomes = self._blocklist.block_acquisitions(
                (acquisition_id,),
                reason=reason,
                remove=True,
                delete_data=True,
                search=search,
            )
        for outcome in outcomes:
            problem = outcome.error or outcome.removal_error or outcome.search_error
            if problem:
                logger.warning(
                    "could not fully fail stalled download %s: %s", title, strip_urls(problem)
                )


def _outage(client: str, entries: Collection[StallEntry]) -> bool:
    """Two or more transfers on the client, all idle and none moving: likely its link."""

    peers = [entry for entry in entries if entry.client == client]
    idle = sum(1 for entry in peers if entry.idle)
    return idle >= 2 and not any(entry.moving for entry in peers)

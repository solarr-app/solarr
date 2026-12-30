"""How long a settled acquisition keeps the releases its search refused.

Every acquisition stores each release its search refused, about 150 of them,
so a person can see why a release was not grabbed. Upstream keeps none past
the search. Solarr keeps them while they answer a question someone may ask:
for as long as the acquisition is live, and for 30 days after it imported or
failed. An hourly pass forgets the rest, a batch per host write, so a large
first pass does not hold the write for long.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Protocol

from solarr.host import WriteCoordinator
from solarr.log_text import counted
from solarr.system.scheduler import ScheduledTask, StopSignal

__all__ = [
    "REJECTION_RETENTION",
    "REJECTION_RETENTION_TASK",
    "RejectionRetention",
]

logger = logging.getLogger(__name__)

REJECTION_RETENTION_TASK = "acquisition.rejections"
#: A settled acquisition keeps its rejections this long.
REJECTION_RETENTION = timedelta(days=30)
_INTERVAL = timedelta(hours=1)
#: Acquisitions whose rejections one host write forgets.
_BATCH = 100


class RejectionStore(Protocol):
    def prune_rejections(self, finished_before: datetime, limit: int) -> int: ...


class RejectionRetention:
    def __init__(
        self,
        store: RejectionStore,
        writes: WriteCoordinator,
        *,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._store = store
        self._writes = writes
        self._clock = clock

    def task(self) -> ScheduledTask:
        return ScheduledTask(
            REJECTION_RETENTION_TASK, lambda: _INTERVAL, lambda: True, self.run_scheduled
        )

    def run_scheduled(self, stop: StopSignal) -> str:
        cutoff = self._clock() - REJECTION_RETENTION
        pruned = 0
        while not stop.is_set():
            batch = self._writes.run(lambda: self._store.prune_rejections(cutoff, _BATCH))
            pruned += batch
            if batch < _BATCH:
                break
        if pruned:
            logger.info(
                "forgot the refused releases of %s settled over %d days ago",
                counted(pruned, "download"),
                REJECTION_RETENTION.days,
            )
        summary = (
            f"forgot the refused releases of {counted(pruned, 'download')} "
            f"settled before {cutoff:%Y-%m-%d}"
        )
        return f"{summary}; stopped by shutdown" if stop.is_set() else summary

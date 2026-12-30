"""Which Solarr releases this host does not run yet (ADR-0087).

GitHub is asked only when someone reads the answer, never in the background.
An answer is kept in memory and reused; a failure is not asked again at once.
"""

from __future__ import annotations

import json
import logging
import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from threading import Lock
from time import monotonic
from typing import TYPE_CHECKING, Literal

from packaging.version import InvalidVersion, Version

from solarr import __version__
from solarr.bounded_fetch import bounded_fetch
from solarr.log_text import strip_urls

if TYPE_CHECKING:
    from solarr.system.diagnostics import SettingValues

__all__ = [
    "RETRY_AFTER",
    "REUSE_FOR",
    "Release",
    "UpdateCheckSettings",
    "UpdateChecker",
    "UpdateReport",
    "fetch_github_releases",
]

logger = logging.getLogger(__name__)

UPDATE_CHECK_SETTING = "updates.check_enabled"
REPOSITORY_URL = "https://github.com/solarr-app/solarr"
RELEASES_API_URL = "https://api.github.com/repos/solarr-app/solarr/releases?per_page=100"
# Under the 10 seconds the command line waits for an answer.
TIMEOUT_SECONDS = 5.0
MAX_BYTES = 5 * 1024 * 1024
REUSE_FOR = timedelta(hours=6)
RETRY_AFTER = timedelta(minutes=15)

#: Application tags only: the other packages' tags carry a prefix (docs/releasing.md).
_TAG = re.compile(r"v\d[0-9A-Za-z.]*")
#: A build older than the first release does not know its version: a tree without
#: tags builds as 0.0.0, and a clone without them as 0.1.devN.
_FIRST_RELEASE = Version("0.1.0")

UpdateStatus = Literal["available", "current", "unknown", "off"]


@dataclass(frozen=True, slots=True)
class Release:
    """One published release and its notes, which are Markdown."""

    version: str
    published_at: str | None
    url: str
    notes: str


@dataclass(frozen=True, slots=True)
class UpdateReport:
    """What this version is missing.

    ``releases`` holds every newer release, newest first. With none, it holds
    the release this version is or was built after. An ``unknown`` version is
    told of the latest only. ``failed`` says the last request failed, so the
    rest is what an earlier one found, or nothing.
    """

    status: UpdateStatus
    latest: Release | None = None
    releases: tuple[Release, ...] = ()
    checked_at: str | None = None
    failed: bool = False


class UpdateCheckSettings:
    """Whether the host may ask GitHub for releases. Unsaved is on."""

    def __init__(self, settings: SettingValues) -> None:
        self._settings = settings

    def enabled(self) -> bool:
        return self._settings.get(UPDATE_CHECK_SETTING) != "false"

    def set_enabled(self, enabled: bool) -> bool:
        self._settings.set(UPDATE_CHECK_SETTING, "true" if enabled else "false")
        logger.info("update check %s", "on" if enabled else "off")
        return enabled


def fetch_github_releases() -> bytes:
    """The newest releases, as GitHub's API lists them."""

    return bounded_fetch(
        RELEASES_API_URL,
        headers={"Accept": "application/vnd.github+json", "User-Agent": "Solarr"},
        timeout=TIMEOUT_SECONDS,
        max_bytes=MAX_BYTES,
        thread_name="solarr-update-check",
    )


def _parse_releases(body: bytes) -> tuple[tuple[Version, Release], ...]:
    """The stable application releases, newest version first."""

    rows = json.loads(body)
    if not isinstance(rows, list):
        raise ValueError("the answer is not a list of releases")  # noqa: TRY004 -- bad data, not a bug
    found: dict[Version, Release] = {}
    for row in rows:
        if not isinstance(row, dict) or row.get("draft") or row.get("prerelease"):
            continue
        tag = row.get("tag_name")
        if not isinstance(tag, str) or _TAG.fullmatch(tag) is None:
            continue
        try:
            version = Version(tag)
        except InvalidVersion:
            continue
        if version.is_prerelease:
            continue
        published, notes = row.get("published_at"), row.get("body")
        found[version] = Release(
            version=str(version),
            published_at=published if isinstance(published, str) else None,
            url=f"{REPOSITORY_URL}/releases/tag/{tag}",
            notes=notes if isinstance(notes, str) else "",
        )
    if not found:
        raise ValueError("the answer names no release")
    return tuple(sorted(found.items(), key=lambda entry: entry[0], reverse=True))


def _known_version(text: str) -> Version | None:
    try:
        version = Version(text)
    except InvalidVersion:
        return None
    return version if version >= _FIRST_RELEASE else None


class UpdateChecker:
    """Compares the running version with the published releases."""

    def __init__(
        self,
        settings: UpdateCheckSettings,
        *,
        version: str = __version__,
        fetch: Callable[[], bytes] = fetch_github_releases,
        clock: Callable[[], float] = monotonic,
    ) -> None:
        self._settings = settings
        self._version = _known_version(version)
        self._fetch = fetch
        self._clock = clock
        # Held while asking, so simultaneous readers share one request.
        self._lock = Lock()
        #: Built from a commit that is not a release, or from an edited one.
        self.development = self._version is not None and (
            self._version.is_devrelease or self._version.local is not None
        )
        self._releases: tuple[tuple[Version, Release], ...] = ()
        self._checked_at: str | None = None
        self._failed = False
        self._ask_after: float | None = None

    def report(self) -> UpdateReport:
        """The answer in hand, asking GitHub first when it is due."""

        if not self._settings.enabled():
            return UpdateReport(status="off")
        with self._lock:
            if self._ask_after is None or self._clock() >= self._ask_after:
                self._ask()
            releases, checked_at, failed = self._releases, self._checked_at, self._failed
        if not releases:
            return UpdateReport(status="unknown", failed=failed)
        latest = releases[0][1]
        status: UpdateStatus
        if self._version is None:
            status, listed = "unknown", (latest,)
        else:
            newer = tuple(entry for version, entry in releases if version > self._version)
            running = tuple(entry for version, entry in releases if version <= self._version)
            status = "available" if newer else "current"
            listed = newer or running[:1]
        return UpdateReport(status, latest, listed, checked_at, failed)

    def _ask(self) -> None:
        try:
            self._releases = _parse_releases(self._fetch())
        except Exception as error:  # noqa: BLE001 -- a failed check is an answer, not a fault
            logger.info("update check failed: %s", strip_urls(str(error)))
            self._failed = True
            self._ask_after = self._clock() + RETRY_AFTER.total_seconds()
            return
        self._failed = False
        self._checked_at = datetime.now(UTC).isoformat()
        self._ask_after = self._clock() + REUSE_FOR.total_seconds()

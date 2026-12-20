"""Automatic per-episode scene numbering from TheXEM (ADR-0080).

TheXEM (``https://thexem.info``) maps TVDB episode numbers onto release-group
scene numbers for anime and split-season series. It is a small, keyless
community service behind Cloudflare, so every per-series lookup is gated behind
a cached ``/map/havemap?origin=tvdb`` index (12-hour TTL), bounded by timeouts
and body limits, and protected by exponential back-off on failure. Outages
never fail a metadata refresh or clear held scene numbers.
"""

from __future__ import annotations

import http.client
import json
import logging
from collections.abc import Callable, Mapping, Sequence
from concurrent.futures import Future
from dataclasses import dataclass
from datetime import timedelta
from threading import Lock, Thread
from time import monotonic
from typing import TYPE_CHECKING, Protocol
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

from solarr._version import __version__
from solarr.log_text import strip_urls
from solarr.media import EpisodeRecord, SceneNumber

if TYPE_CHECKING:
    from solarr.diagnostics import SettingValues

__all__ = [
    "BACKOFF_BASE",
    "BACKOFF_MAX",
    "HAVEMAP_TTL",
    "THEXEM_BASE_URL",
    "THEXEM_ENABLED_SETTING",
    "THEXEM_MAX_BYTES",
    "THEXEM_TIMEOUT_SECONDS",
    "SceneNumberLookup",
    "SceneNumberingSettings",
    "TheXemClient",
    "XemError",
    "XemFetch",
    "XemLocator",
    "XemMapping",
    "merge_scene_numbers",
    "parse_havemap",
    "parse_series_mappings",
    "resolve_xem_scene_numbers",
    "select_differing_scene_numbers",
    "urlopen_thexem",
]

logger = logging.getLogger(__name__)

THEXEM_ENABLED_SETTING = "scene_numbering.thexem_enabled"
THEXEM_BASE_URL = "https://thexem.info"
THEXEM_TIMEOUT_SECONDS = 10.0
THEXEM_MAX_BYTES = 5 * 1024 * 1024
HAVEMAP_TTL = timedelta(hours=12)
BACKOFF_BASE = timedelta(minutes=15)
BACKOFF_MAX = timedelta(hours=6)

XemFetch = Callable[[str], bytes]


class XemError(RuntimeError):
    """Raised when TheXEM cannot be reached or returns an unusable payload."""


class SceneNumberingSettings:
    """Whether automatic scene numbering from TheXEM is enabled (ADR-0080).

    Unsaved or unreadable is on, matching upstream so anime and
    split-season series work without hidden setup.
    """

    def __init__(self, settings: SettingValues) -> None:
        self._settings = settings

    def enabled(self) -> bool:
        return self._settings.get(THEXEM_ENABLED_SETTING) != "false"

    def set_enabled(self, enabled: bool) -> bool:
        self._settings.set(THEXEM_ENABLED_SETTING, "true" if enabled else "false")
        logger.info("TheXEM scene numbering %s", "on" if enabled else "off")
        return enabled


class SceneNumberLookup(Protocol):
    """Fetch raw TheXEM mappings for one TVDB series ID, or None when unavailable."""

    def fetch_mappings(self, tvdb_id: int | None) -> tuple[XemMapping, ...] | None: ...


@dataclass(frozen=True, slots=True)
class XemLocator:
    """One side of a TheXEM episode entry.

    ``season`` and ``episode`` come together; both are ``None`` on a scene entry
    that carries only an absolute number (``(0, 0)`` placeholder in TheXEM).
    """

    season: int | None
    episode: int | None
    absolute: int | None = None


@dataclass(frozen=True, slots=True)
class XemMapping:
    """One TVDB episode mapped to its scene release numbering."""

    tvdb: XemLocator
    scene: XemLocator


def urlopen_thexem(url: str) -> bytes:
    """Fetch one JSON document from TheXEM with bounded time and size."""

    if urlsplit(url).scheme.lower() not in ("http", "https"):
        raise ValueError("TheXEM URL must be an http or https URL")
    request = Request(
        url,
        headers={
            "Accept": "application/json",
            "User-Agent": f"Solarr/{__version__}",
        },
    )
    # On its own daemon thread: a socket timeout bounds one wait, not a lookup,
    # a redirect or an answer that drips, so the caller stops waiting instead.
    answer: Future[bytes] = Future()

    def fetch() -> None:
        try:
            with urlopen(request, timeout=THEXEM_TIMEOUT_SECONDS) as response:
                answer.set_result(response.read(THEXEM_MAX_BYTES + 1))
        except BaseException as error:  # noqa: BLE001 -- handed to the caller
            answer.set_exception(error)

    Thread(target=fetch, name="solarr-thexem", daemon=True).start()
    try:
        body = answer.result(timeout=THEXEM_TIMEOUT_SECONDS)
    except HTTPError as error:
        raise XemError(f"TheXEM returned HTTP {error.code}") from None
    except (URLError, TimeoutError, OSError, http.client.HTTPException) as error:
        raise XemError(f"TheXEM request failed: {error}") from None
    if len(body) > THEXEM_MAX_BYTES:
        raise XemError("TheXEM response exceeded size limit")
    return body


def _strict_int(value: object) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, str) and value.isdigit():
        return int(value)
    return None


def _locator(raw: object, *, allow_absolute_only: bool) -> XemLocator | None:
    if not isinstance(raw, Mapping):
        return None
    season = _strict_int(raw.get("season"))
    episode = _strict_int(raw.get("episode"))
    if season is None or episode is None or season < 0 or episode < 0:
        season, episode = None, None
    elif season == 0 and episode == 0:
        # TheXEM uses (0, 0) as an empty season/episode placeholder.
        season, episode = None, None
    raw_absolute = _strict_int(raw.get("absolute"))
    absolute = raw_absolute if raw_absolute is not None and raw_absolute > 0 else None
    if season is None and (not allow_absolute_only or absolute is None):
        return None
    return XemLocator(season, episode, absolute)


def parse_havemap(payload: object) -> frozenset[int]:
    """Parse ``/map/havemap?origin=tvdb`` into the set of mapped TVDB series IDs."""

    if not isinstance(payload, Mapping) or payload.get("result") != "success":
        raise XemError("TheXEM havemap response did not succeed")
    data = payload.get("data")
    if not isinstance(data, list):
        raise XemError("TheXEM havemap payload has no data list")
    ids: set[int] = set()
    for item in data:
        parsed = _strict_int(item)
        if parsed is not None and parsed > 0:
            ids.add(parsed)
    return frozenset(ids)


def parse_series_mappings(payload: object) -> tuple[XemMapping, ...]:
    """Parse ``/map/all?id=<tvdb>&origin=tvdb`` into TVDB → scene mappings.

    Each row may pair ``scene`` (or ``scene_2`` when ``scene`` is absent) with
    ``tvdb`` and optionally ``tvdb_2`` (two TVDB episodes released as one scene
    episode).
    """

    if not isinstance(payload, Mapping) or payload.get("result") != "success":
        raise XemError("TheXEM series map response did not succeed")
    data = payload.get("data")
    if not isinstance(data, list):
        raise XemError("TheXEM series map payload has no data list")
    mappings: list[XemMapping] = []
    for row in data:
        if not isinstance(row, Mapping):
            continue
        scene = _locator(row.get("scene"), allow_absolute_only=True) or _locator(
            row.get("scene_2"), allow_absolute_only=True
        )
        if scene is None:
            continue
        for key in ("tvdb", "tvdb_2"):
            tvdb = _locator(row.get(key), allow_absolute_only=False)
            if tvdb is not None:
                mappings.append(XemMapping(tvdb, scene))
    return tuple(mappings)


def _differs_from_tvdb(episode: EpisodeRecord, entry: SceneNumber) -> bool:
    if (
        entry.season is not None
        and entry.number is not None
        and (entry.season != episode.season or entry.number != episode.number)
    ):
        return True
    return entry.absolute is not None and (entry.absolute,) != episode.absolute_numbers


def select_differing_scene_numbers(
    episodes: Sequence[EpisodeRecord], entries: Sequence[SceneNumber]
) -> tuple[SceneNumber, ...]:
    """Keep entries that differ from TVDB or share a scene locator with one that does.

    If every entry matches its episode's TVDB numbering, nothing is returned so
    shows present on TheXEM only for non-scene mappings keep
    ``useSceneNumbering: false``. Retaining identity entries that collide with a
    differing entry's scene locator preserves 2-to-1 double-episode releases.
    """

    by_key = {entry.episode: entry for entry in entries}
    differing_keys: set[str] = set()
    for episode in episodes:
        entry = by_key.get(episode.item.key)
        if entry is not None and _differs_from_tvdb(episode, entry):
            differing_keys.add(episode.item.key)
    if not differing_keys:
        return ()
    used_pairs = {
        (entry.season, entry.number)
        for key in differing_keys
        if (entry := by_key[key]).season is not None and entry.number is not None
    }
    used_absolutes = {
        entry.absolute for key in differing_keys if (entry := by_key[key]).absolute is not None
    }
    kept: list[SceneNumber] = []
    for episode in episodes:
        entry = by_key.get(episode.item.key)
        if entry is None:
            continue
        pair_collides = (
            entry.season is not None
            and entry.number is not None
            and (entry.season, entry.number) in used_pairs
        )
        absolute_collides = entry.absolute is not None and entry.absolute in used_absolutes
        if episode.item.key in differing_keys or pair_collides or absolute_collides:
            kept.append(entry)
    return tuple(kept)


def resolve_xem_scene_numbers(
    episodes: Sequence[EpisodeRecord], mappings: Sequence[XemMapping]
) -> tuple[SceneNumber, ...]:
    """Resolve TheXEM mappings onto ``episodes``, extrapolating unmapped airing episodes."""

    by_tvdb: dict[tuple[int, int], XemMapping] = {}
    for mapping in mappings:
        if mapping.tvdb.season is None or mapping.tvdb.episode is None:
            continue
        by_tvdb.setdefault((mapping.tvdb.season, mapping.tvdb.episode), mapping)

    matched: dict[str, XemMapping] = {}
    for episode in episodes:
        mapping = by_tvdb.get((episode.season, episode.number))
        if mapping is not None:
            matched[episode.item.key] = mapping
    if not matched:
        return ()

    mapped_scene_pairs = {
        (m.scene.season, m.scene.episode)
        for m in matched.values()
        if m.scene.season is not None and m.scene.episode is not None
    }
    last_in_season: dict[int, XemMapping] = {}
    for mapping in matched.values():
        if (
            mapping.tvdb.season is None
            or mapping.tvdb.episode is None
            or mapping.tvdb.season <= 0
            or mapping.scene.season is None
            or mapping.scene.episode is None
            or mapping.scene.season <= 0
        ):
            continue
        previous = last_in_season.get(mapping.tvdb.season)
        if (
            previous is None
            or previous.tvdb.episode is None
            or mapping.tvdb.episode > previous.tvdb.episode
        ):
            last_in_season[mapping.tvdb.season] = mapping
    max_mapped_season = max(last_in_season, default=None)

    resolved: list[SceneNumber] = []
    for episode in episodes:
        direct = matched.get(episode.item.key)
        if direct is not None:
            resolved.append(
                SceneNumber(
                    episode.item.key,
                    direct.scene.season,
                    direct.scene.episode,
                    direct.scene.absolute,
                    source="thexem",
                    unverified=False,
                )
            )
            continue
        if episode.season <= 0:
            continue
        extrapolated = _extrapolate_episode(
            episode, last_in_season, max_mapped_season, mapped_scene_pairs
        )
        if extrapolated is not None:
            resolved.append(extrapolated)

    return select_differing_scene_numbers(episodes, resolved)


def _extrapolate_episode(
    episode: EpisodeRecord,
    last_in_season: Mapping[int, XemMapping],
    max_mapped_season: int | None,
    mapped_scene_pairs: set[tuple[int, int]],
) -> SceneNumber | None:
    anchor = last_in_season.get(episode.season)
    if (
        anchor is not None
        and anchor.tvdb.episode is not None
        and anchor.scene.season is not None
        and anchor.scene.episode is not None
        and episode.number > anchor.tvdb.episode
    ):
        delta = episode.number - anchor.tvdb.episode
        scene_season = anchor.scene.season
        scene_number = anchor.scene.episode + delta
        scene_absolute = None if anchor.scene.absolute is None else anchor.scene.absolute + delta
    elif max_mapped_season is not None and episode.season > max_mapped_season:
        anchor = last_in_season[max_mapped_season]
        if anchor.tvdb.season is None or anchor.scene.season is None:
            return None
        scene_season = anchor.scene.season + (episode.season - anchor.tvdb.season)
        scene_number = episode.number
        scene_absolute = None
        if (
            anchor.scene.absolute is not None
            and anchor.tvdb.absolute is not None
            and len(episode.absolute_numbers) == 1
            and episode.absolute_numbers[0] > anchor.tvdb.absolute
        ):
            scene_absolute = anchor.scene.absolute + (
                episode.absolute_numbers[0] - anchor.tvdb.absolute
            )
    else:
        return None
    if (scene_season, scene_number) in mapped_scene_pairs:
        return None
    return SceneNumber(
        episode.item.key,
        scene_season,
        scene_number,
        scene_absolute,
        source="thexem",
        unverified=True,
    )


def merge_scene_numbers(
    held: Sequence[SceneNumber],
    fetched: Sequence[SceneNumber] | None,
    *,
    episodes: Sequence[EpisodeRecord],
) -> tuple[SceneNumber, ...]:
    """Merge fresh TheXEM scene numbers with held entries (ADR-0080).

    - ``fetched is None`` (TheXEM disabled, unavailable or skipped) keeps every
      held entry whose episode survived unchanged.
    - Otherwise manual entries for surviving episodes are always kept and fresh
      TheXEM entries fill every other surviving episode.
    """

    order = {episode.item.key: position for position, episode in enumerate(episodes)}
    if fetched is None:
        return tuple(
            sorted(
                (entry for entry in held if entry.episode in order),
                key=lambda entry: order[entry.episode],
            )
        )
    merged: dict[str, SceneNumber] = {}
    for entry in held:
        if entry.episode in order and entry.source == "manual":
            merged[entry.episode] = entry
    for entry in fetched:
        if entry.episode in order and entry.episode not in merged:
            merged[entry.episode] = entry
    return tuple(sorted(merged.values(), key=lambda entry: order[entry.episode]))


class TheXemClient:
    """Cached, backed-off HTTP client for TheXEM's TVDB → scene mappings."""

    def __init__(
        self,
        settings: SceneNumberingSettings,
        *,
        fetch: XemFetch = urlopen_thexem,
        clock: Callable[[], float] = monotonic,
        base_url: str = THEXEM_BASE_URL,
        havemap_ttl: float = HAVEMAP_TTL.total_seconds(),
    ) -> None:
        self._settings = settings
        self._fetch = fetch
        self._clock = clock
        self._base_url = base_url.rstrip("/")
        self._havemap_ttl = havemap_ttl
        self._lock = Lock()
        self._havemap_lock = Lock()
        self._havemap: frozenset[int] | None = None
        self._havemap_expires: float = 0.0
        self._failures: int = 0
        self._backoff_until: float = 0.0

    def fetch_mappings(self, tvdb_id: int | None) -> tuple[XemMapping, ...] | None:
        """Fetch raw TheXEM mappings for ``tvdb_id``, or None on outage/skip.

        Returns ``()`` when a healthy ``havemap`` confirms ``tvdb_id`` has no
        TheXEM map, and ``None`` when disabled, unmapped by ID, or unreachable.
        """

        if not self._settings.enabled() or tvdb_id is None or tvdb_id <= 0:
            return None
        havemap = self._get_havemap()
        if havemap is None:
            return None
        if tvdb_id not in havemap:
            return ()
        with self._lock:
            if self._clock() < self._backoff_until:
                return None
        url = f"{self._base_url}/map/all?id={tvdb_id}&origin=tvdb"
        try:
            payload = _decode_json(self._fetch(url))
            mappings = parse_series_mappings(payload)
        except Exception as error:  # noqa: BLE001 -- outage must never fail a refresh
            self._record_failure(f"map for TVDB {tvdb_id}", error)
            return None
        self._record_success()
        return mappings

    def lookup_series(
        self, tvdb_id: int | None, episodes: Sequence[EpisodeRecord]
    ) -> tuple[SceneNumber, ...] | None:
        """Fetch and resolve TheXEM mappings for ``tvdb_id``, or None on outage/skip."""

        if not episodes:
            return None
        mappings = self.fetch_mappings(tvdb_id)
        if mappings is None:
            return None
        return resolve_xem_scene_numbers(episodes, mappings)

    def _get_havemap(self) -> frozenset[int] | None:
        now = self._clock()
        with self._lock:
            if self._havemap is not None and now < self._havemap_expires:
                return self._havemap
            if now < self._backoff_until:
                return None
        with self._havemap_lock:
            now = self._clock()
            with self._lock:
                if self._havemap is not None and now < self._havemap_expires:
                    return self._havemap
                if now < self._backoff_until:
                    return None
            url = f"{self._base_url}/map/havemap?origin=tvdb"
            try:
                payload = _decode_json(self._fetch(url))
                ids = parse_havemap(payload)
            except Exception as error:  # noqa: BLE001 -- outage must never fail a refresh
                self._record_failure("havemap", error)
                return None
            with self._lock:
                self._havemap = ids
                self._havemap_expires = self._clock() + self._havemap_ttl
                self._failures = 0
                self._backoff_until = 0.0
            return ids

    def _record_success(self) -> None:
        with self._lock:
            self._failures = 0
            self._backoff_until = 0.0

    def _record_failure(self, what: str, error: Exception) -> None:
        with self._lock:
            self._failures += 1
            delay = min(
                BACKOFF_MAX.total_seconds(),
                BACKOFF_BASE.total_seconds() * (2 ** (self._failures - 1)),
            )
            self._backoff_until = self._clock() + delay
            failures = self._failures
        if failures == 1:
            logger.warning(
                "TheXEM %s failed (%s); keeping held scene numbers and backing off %.0f min",
                what,
                strip_urls(str(error)) or type(error).__name__,
                delay / 60,
            )
        else:
            logger.debug(
                "TheXEM %s failed again (%s); backing off %.0f min",
                what,
                strip_urls(str(error)) or type(error).__name__,
                delay / 60,
            )


def _decode_json(body: bytes) -> object:
    try:
        return json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as error:
        raise XemError(f"TheXEM returned invalid JSON: {error}") from None

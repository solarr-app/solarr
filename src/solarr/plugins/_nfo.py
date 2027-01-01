"""Host-owned cache, pacing, rate-limit cooldown and unsupported memory for release NFO reads."""

from __future__ import annotations

import logging
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from threading import Lock
from time import monotonic, sleep
from typing import Protocol, runtime_checkable

from solarr_parser import audiobook_parser
from solarr_plugin_api import Release, ReleaseNfo

__all__ = ["NfoCache", "NfoPolicy", "NfoSources", "merge_release_nfo"]

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class NfoPolicy:
    """Knobs controlling host-owned NFO caching, pacing and cooldowns."""

    clock: Callable[[], float] = monotonic
    pause: Callable[[float], None] = sleep
    min_interval: float = 1.0
    cache_ttl: float = 24 * 60 * 60.0
    missing_ttl: float = 6 * 60 * 60.0
    unsupported_ttl: float = 7 * 24 * 60 * 60.0
    default_cooldown: float = 60.0
    max_cooldown: float = 900.0
    max_entries: int = 2048


@runtime_checkable
class NfoSources(Protocol):
    """Host capability for cached and rate-limited release NFO lookups."""

    def cached_nfo(self, key: str, release: Release) -> ReleaseNfo | None: ...

    def read_nfo(self, key: str, release: Release, timeout: float = 5.0) -> ReleaseNfo | None: ...


def merge_release_nfo(release: Release, nfo: ReleaseNfo) -> Release:
    """Fill blank/None audiobook metadata fields on ``release`` from ``nfo``."""

    if nfo.status != "ok":
        return release
    lead = release.lead_narrator or nfo.lead_narrator
    runtime = (
        release.runtime_minutes if release.runtime_minutes is not None else nfo.runtime_minutes
    )
    abridged = release.abridged if release.abridged is not None else nfo.abridged
    asin = release.asin or nfo.asin
    if (lead, runtime, abridged, asin) == (
        release.lead_narrator,
        release.runtime_minutes,
        release.abridged,
        release.asin,
    ):
        return release
    return replace(
        release,
        lead_narrator=lead,
        runtime_minutes=runtime,
        abridged=abridged,
        asin=asin,
    )


def _normalize_nfo(nfo: ReleaseNfo) -> ReleaseNfo:
    if nfo.status != "ok":
        return nfo
    lead = nfo.lead_narrator
    runtime = nfo.runtime_minutes
    abridged = nfo.abridged
    asin = nfo.asin
    if nfo.text.strip() and (not lead or runtime is None or abridged is None or not asin):
        parsed = audiobook_parser.parse_nfo(nfo.text)
        lead = lead or parsed.lead_narrator
        runtime = runtime if runtime is not None else parsed.runtime_minutes
        abridged = abridged if abridged is not None else parsed.abridged
        asin = asin or parsed.asin
    return ReleaseNfo(
        "ok",
        lead_narrator=lead,
        runtime_minutes=runtime,
        abridged=abridged,
        asin=asin,
    )


@dataclass(frozen=True, slots=True)
class _CachedNfo:
    value: ReleaseNfo
    expires_at: float


@dataclass(slots=True)
class _IndexerState:
    lock: Lock = field(default_factory=Lock)
    unsupported_until: float = 0.0
    rate_limited_until: float = 0.0
    next_request_at: float = 0.0


class NfoCache:
    """Thread-safe LRU cache with per-indexer pacing and cooldowns."""

    def __init__(self, policy: NfoPolicy | None = None) -> None:
        resolved = NfoPolicy() if policy is None else policy
        if resolved.max_entries < 1:
            raise ValueError("NFO cache max_entries must be positive")
        self._policy = resolved
        self._guard = Lock()
        self._entries: OrderedDict[tuple[str, str], _CachedNfo] = OrderedDict()
        self._indexers: dict[str, _IndexerState] = {}

    def _cache_key(self, key: str, release: Release) -> tuple[str, str]:
        return (key, release.guid or release.info_url or release.download_url)

    def _state(self, key: str) -> _IndexerState:
        with self._guard:
            state = self._indexers.get(key)
            if state is None:
                state = _IndexerState()
                self._indexers[key] = state
            return state

    def _lookup_locked(self, cache_key: tuple[str, str], now: float) -> ReleaseNfo | None:
        entry = self._entries.get(cache_key)
        if entry is None:
            return None
        if entry.expires_at <= now:
            del self._entries[cache_key]
            return None
        self._entries.move_to_end(cache_key)
        return entry.value

    def _store(
        self,
        cache_key: tuple[str, str],
        value: ReleaseNfo,
        ttl: float,
        *,
        expected_state: _IndexerState | None = None,
    ) -> None:
        expires_at = self._policy.clock() + ttl
        with self._guard:
            if (
                expected_state is not None
                and self._indexers.get(cache_key[0]) is not expected_state
            ):
                return
            self._entries[cache_key] = _CachedNfo(value, expires_at)
            self._entries.move_to_end(cache_key)
            while len(self._entries) > self._policy.max_entries:
                self._entries.popitem(last=False)

    def cached(self, key: str, release: Release) -> ReleaseNfo | None:
        """Return a valid cached NFO result without waiting or performing IO."""

        if release.has_nfo is False:
            return ReleaseNfo("missing")
        now = self._policy.clock()
        cache_key = self._cache_key(key, release)
        with self._guard:
            return self._lookup_locked(cache_key, now)

    def read(
        self,
        key: str,
        release: Release,
        timeout: float,
        invoke: Callable[[float], ReleaseNfo | None],
        name: str,
    ) -> ReleaseNfo | None:
        """Fetch an NFO through cache, unsupported memory, cooldowns and pacing."""

        if release.has_nfo is False:
            return ReleaseNfo("missing")
        deadline = self._policy.clock() + max(0.0, timeout)
        cache_key = self._cache_key(key, release)
        now = self._policy.clock()
        with self._guard:
            hit = self._lookup_locked(cache_key, now)
            if hit is not None:
                return hit
            state = self._indexers.get(key)
            if state is None:
                state = _IndexerState()
                self._indexers[key] = state
            if now < state.unsupported_until or now < state.rate_limited_until:
                return None

        wait_budget = max(0.0, deadline - self._policy.clock())
        if not state.lock.acquire(timeout=wait_budget):
            return None
        try:
            now = self._policy.clock()
            with self._guard:
                hit = self._lookup_locked(cache_key, now)
                if hit is not None:
                    return hit
                if now < state.unsupported_until or now < state.rate_limited_until:
                    return None
                wait = state.next_request_at - now
            remaining = deadline - self._policy.clock()
            if wait > 0:
                if wait >= remaining:
                    return None
                self._policy.pause(wait)
                remaining = deadline - self._policy.clock()
            if remaining <= 0:
                return None
            with self._guard:
                state.next_request_at = self._policy.clock() + self._policy.min_interval
            raw = invoke(remaining)
            if raw is None:
                return None
            now = self._policy.clock()
            if raw.status == "unsupported":
                with self._guard:
                    if self._indexers.get(key) is state:
                        state.unsupported_until = now + self._policy.unsupported_ttl
                logger.info(
                    "indexer %r does not support release NFO reads; skipping future lookups", name
                )
                return None
            if raw.status == "rate_limited":
                requested = (
                    raw.retry_after_seconds
                    if raw.retry_after_seconds is not None
                    else self._policy.default_cooldown
                )
                cooldown = min(self._policy.max_cooldown, max(1.0, requested))
                with self._guard:
                    if self._indexers.get(key) is state:
                        state.rate_limited_until = now + cooldown
                logger.warning(
                    "indexer %r rate-limited release NFO reads; pausing NFO lookups for %.0fs",
                    name,
                    cooldown,
                )
                return None
            if raw.status == "missing":
                missing = ReleaseNfo("missing")
                self._store(cache_key, missing, self._policy.missing_ttl, expected_state=state)
                return missing
            normalized = _normalize_nfo(raw)
            self._store(cache_key, normalized, self._policy.cache_ttl, expected_state=state)
            return normalized
        finally:
            state.lock.release()

    def forget(self, key: str) -> None:
        """Drop cached entries, cooldowns and unsupported memory for ``key``."""

        with self._guard:
            self._indexers.pop(key, None)
            stale = [cache_key for cache_key in self._entries if cache_key[0] == key]
            for cache_key in stale:
                del self._entries[cache_key]

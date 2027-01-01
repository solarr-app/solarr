"""Transport-independent lifecycle and operations for configured Indexer instances."""

from __future__ import annotations

import logging
from collections.abc import Mapping, Sequence
from datetime import datetime
from typing import cast, override
from urllib.parse import urlsplit

from solarr.host import WriteCoordinator
from solarr.plugins._nfo import NfoCache, NfoPolicy, NfoSources, merge_release_nfo
from solarr.plugins.channel import PluginChannel, PluginStarting, PluginUnavailable
from solarr.plugins.lifecycle import InstanceStatus, PluginInstanceService, PreparedPlugin
from solarr.plugins.provider_status import ProviderStatusService
from solarr.plugins.registry import ActivationError, PluginRegistry
from solarr.storage.plugins import PluginInstance, PluginInstanceStore
from solarr.storage.provider_status import ProviderStatus
from solarr_plugin_api import (
    FeedRequest,
    Indexer,
    IndexerQuery,
    ProbeResult,
    Release,
    ReleaseNfo,
)

__all__ = ["IndexerService", "InstanceStatus", "NfoPolicy", "NfoSources", "merge_release_nfo"]

logger = logging.getLogger(__name__)


def _synced_address(instance: PluginInstance) -> tuple[str, str] | None:
    """The source a synced indexer goes through, and its number there.

    An application that syncs its indexers gives each the address
    ``{its own address}/{number}`` (``docs/prowlarr-sync-capture.md``).
    Provenance is what tells a synced instance from one entered by hand.
    """

    url = instance.configuration.get("url")
    if instance.provenance is None or not isinstance(url, str):
        return None
    try:
        parts = urlsplit(url.strip())
    except ValueError:
        return None
    base, _, number = parts.path.rstrip("/").rpartition("/")
    if not number.isdecimal():
        return None
    return f"{parts.scheme}://{parts.netloc.lower()}{base}", number


def _share_a_source(instances: Sequence[PluginInstance]) -> bool:
    """Whether two distinct indexers here go through one source.

    The series and movie entries of one indexer have one address, so they
    count once.
    """

    addresses = {address for item in instances if (address := _synced_address(item)) is not None}
    return len({source for source, _ in addresses}) < len(addresses)


class IndexerService(PluginInstanceService[Indexer]):
    def __init__(
        self,
        registry: PluginRegistry[Indexer],
        store: PluginInstanceStore,
        writes: WriteCoordinator,
        *,
        status: ProviderStatusService | None = None,
        channel: PluginChannel | None = None,
        nfo_policy: NfoPolicy | None = None,
    ) -> None:
        super().__init__(registry, store, writes, kind_label="indexer", channel=channel)
        # Without a status service no indexer is ever backed off.
        self._backoff = status
        self._nfo = NfoCache(nfo_policy)

    # -- failure back-off (ADR-0059) -----------------------------------------

    def blocked(self, keys: Sequence[str]) -> Mapping[str, datetime]:
        """Each of ``keys`` backed off after failures, with when it may be asked again.

        Search, RSS sync and the sweep leave these out, as upstream's
        ``IndexerFactory`` filters blocked indexers from every enabled list.
        """

        if self._backoff is None:
            return {}
        blocked = self._backoff.blocked(keys)
        if not logger.isEnabledFor(logging.DEBUG):
            return blocked
        for key, until in blocked.items():
            logger.debug(
                "temporarily ignoring indexer %r until %s due to recent failures",
                self.display_name(key),
                until.isoformat(timespec="seconds"),
            )
        return blocked

    def record_success(self, key: str) -> None:
        if self._backoff is not None:
            self._backoff.record_success(key, lambda: self.display_name(key))

    def record_failure(self, key: str) -> None:
        if self._backoff is not None:
            self._backoff.record_failure(key, lambda: self.display_name(key))

    def statuses(self) -> tuple[tuple[ProviderStatus, bool], ...]:
        """Every recorded status, and whether that indexer is skipped now."""

        if self._backoff is None:
            return ()
        now = self._backoff.now()
        return tuple((status, status.disabled(now)) for status in self._backoff.all())

    def unavailable_after_failures(self) -> tuple[int, tuple[str, ...], bool]:
        """How many indexers are enabled, the names of those backed off now, and
        whether several of those were synced from one source.

        Upstream's ``IndexerStatusCheck`` stops naming an indexer six hours
        after its failures began; Solarr names it for as long as it is
        skipped, so the check cannot read healthy while every search finds
        every indexer unavailable (ADR-0059).
        """

        enabled = [view.instance for view in self.list() if view.instance.enabled]
        if self._backoff is None:
            return len(enabled), (), False
        blocked = self._backoff.blocked(instance.key for instance in enabled)
        failing = [instance for instance in enabled if instance.key in blocked]
        return (
            len(enabled),
            tuple(instance.name for instance in failing),
            _share_a_source(failing),
        )

    @override
    def test(
        self,
        plugin_id: str,
        config_schema_version: int,
        configuration: Mapping[str, object],
        *,
        instance_key: str | None = None,
        retain_secret_fields: Sequence[str] = (),
    ) -> ProbeResult:
        """Probe a candidate; a saved indexer's outcome counts as an answer.

        Upstream's ``IndexerFactory.Test`` records success or failure for a
        saved definition, so a fixed indexer need not wait out its back-off.
        """

        result = super().test(
            plugin_id,
            config_schema_version,
            configuration,
            instance_key=instance_key,
            retain_secret_fields=retain_secret_fields,
        )
        if instance_key is not None:
            if result.ok:
                self.record_success(instance_key)
            else:
                self.record_failure(instance_key)
        return result

    @override
    def add(
        self,
        instance: PluginInstance,
        *,
        distinct_name: bool = False,
        prepared: PreparedPlugin | None = None,
    ) -> InstanceStatus:
        added = super().add(instance, distinct_name=distinct_name, prepared=prepared)
        if self._backoff is not None:
            self._backoff.remember(added.instance.key)
        return added

    @override
    def replace(
        self,
        instance: PluginInstance,
        *,
        retain_secret_fields: Sequence[str] = (),
        distinct_name: bool = False,
        prepared: PreparedPlugin | None = None,
    ) -> InstanceStatus:
        replaced = super().replace(
            instance,
            retain_secret_fields=retain_secret_fields,
            distinct_name=distinct_name,
            prepared=prepared,
        )
        self._nfo.forget(instance.key)
        return replaced

    @override
    def remove(self, key: str) -> None:
        super().remove(key)
        if self._backoff is not None:
            self._backoff.forget(key)
        self._nfo.forget(key)

    def cached_nfo(self, key: str, release: Release) -> ReleaseNfo | None:
        """Return a valid cached NFO result without waiting or performing IO."""

        return self._nfo.cached(key, release)

    def read_nfo(self, key: str, release: Release, timeout: float = 5.0) -> ReleaseNfo | None:
        """Read a release's NFO via cache, pacing, cooldown and unsupported memory.

        Failures never call ``record_failure`` so an NFO outage cannot back off searches.
        """

        def invoke(budget: float) -> ReleaseNfo | None:
            try:
                return cast(
                    ReleaseNfo,
                    self._call(key, "read_nfo", (release, budget), timeout=budget),
                )
            except (PluginStarting, PluginUnavailable) as error:
                logger.debug(
                    "indexer %r was unavailable for an NFO read: %s",
                    self.display_name(key),
                    error,
                )
                return None
            except TimeoutError:
                logger.warning(
                    "indexer %r did not answer an NFO read in time",
                    self.display_name(key),
                )
                return None
            except Exception as error:  # noqa: BLE001 -- NFO failures never block searches
                logger.warning("%s", self._failure(key, "NFO read", error))
                return None

        return self._nfo.read(key, release, timeout, invoke, self.display_name(key))

    def search(self, key: str, query: IndexerQuery) -> tuple[Release, ...]:
        return self.search_with_timeout(key, query, self._channel.limits.call)

    def search_with_timeout(
        self, key: str, query: IndexerQuery, timeout: float
    ) -> tuple[Release, ...]:
        try:
            return cast(tuple[Release, ...], self._call(key, "search", (query,), timeout=timeout))
        except (TimeoutError, PluginUnavailable):
            # Raised as they are: the host stopped or replaced the worker, which
            # is no failure of the indexer's.
            raise
        except Exception as error:  # noqa: BLE001 -- plugin lifecycle boundary
            raise ActivationError(self._failure(key, "search", error)) from None

    def recent_with_timeout(
        self, key: str, request: FeedRequest, timeout: float
    ) -> tuple[Release, ...]:
        try:
            return cast(
                tuple[Release, ...], self._call(key, "recent", (request, timeout), timeout=timeout)
            )
        except (TimeoutError, PluginUnavailable):
            raise
        except Exception as error:  # noqa: BLE001 -- plugin lifecycle boundary
            raise ActivationError(self._failure(key, "feed read", error)) from None

    def minimum_seeders(self, key: str) -> int:
        """The fewest seeders a release from ``key`` needs; 0 when it asks none.

        Upstream's ``TorrentSeedingSpecification`` accepts a release whose
        indexer is gone or states no minimum, so an instance stopped since it
        answered, or one that fails to say, requires none.
        """

        try:
            minimum = self._call(key, "minimum_seeders")
        except Exception as error:  # noqa: BLE001 -- unavailable seeding policy requires none
            logger.warning("%s", self._failure(key, "minimum_seeders", error))
            return 0
        if not isinstance(minimum, int) or isinstance(minimum, bool):
            logger.warning(
                "indexer %r minimum_seeders answered %s, not a count; requiring none",
                self.display_name(key),
                type(minimum).__name__,
            )
            return 0
        return max(minimum, 0)

    def searches(self, key: str, kind: str) -> bool:
        """Whether ``key`` is configured to search ``kind``; True when it cannot say.

        The adapter itself sends no request for a kind that is off.
        """

        try:
            return self._call(key, "searches", (kind,)) is not False
        except PluginUnavailable:
            # Starting, stopped or replaced: the host's doing, not the indexer's.
            return True
        except Exception as error:  # noqa: BLE001 -- an unknown answer declines nothing
            logger.warning("%s", self._failure(key, "searches", error))
            return True

    def supports_bounded_search(self, key: str) -> bool:
        self._generation(key)
        return True

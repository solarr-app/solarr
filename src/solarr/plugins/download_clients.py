"""Transport-independent lifecycle and operations for configured DownloadClient instances."""

from __future__ import annotations

from collections.abc import Callable
from typing import cast

from solarr.host import WriteCoordinator
from solarr.plugins.channel import PluginCallInterrupted, PluginChannel, PluginStarting
from solarr.plugins.lifecycle import InstanceStatus, PluginInstanceService
from solarr.plugins.registry import ActivationError, PluginRegistry
from solarr.storage.plugins import PluginInstanceStore
from solarr_plugin_api import (
    DownloadClient,
    DownloadHandle,
    DownloadRequest,
    DownloadStatus,
    ReleaseFetchError,
)

__all__ = ["DownloadClientService", "InstanceStatus", "ReleaseNotFetchedError"]


class ReleaseNotFetchedError(ActivationError):
    """An add failed on the release's own download link; the client is not at fault."""


def _link_parts(url: str) -> tuple[str, ...]:
    """A download link as an error may quote it: whole, or its path as ``http.client`` does."""

    if not url:
        return ()
    path = url.partition("://")[2].partition("/")[2]
    return (url, f"/{path}") if path else (url,)


class DownloadClientService(PluginInstanceService[DownloadClient]):
    def __init__(
        self,
        registry: PluginRegistry[DownloadClient],
        store: PluginInstanceStore,
        writes: WriteCoordinator,
        *,
        channel: PluginChannel | None = None,
    ) -> None:
        super().__init__(registry, store, writes, kind_label="download client", channel=channel)

    def start_download(self, key: str, request: DownloadRequest) -> DownloadHandle:
        return self.start_download_with_timeout(key, request, self._channel.limits.call)

    def start_download_with_timeout(
        self,
        key: str,
        request: DownloadRequest,
        timeout: float,
        *,
        on_late: Callable[[DownloadHandle], None] | None = None,
    ) -> DownloadHandle:
        def late(value: object) -> None:
            if on_late is not None:
                on_late(cast(DownloadHandle, value))

        try:
            return cast(
                DownloadHandle,
                self._call(
                    key,
                    "add",
                    (request,),
                    timeout=timeout,
                    on_late=late if on_late is not None else None,
                ),
            )
        except (TimeoutError, PluginStarting, PluginCallInterrupted):
            # An interrupted add may have started the download.
            raise
        except ReleaseFetchError as error:
            reason = self._reason(key, error, _link_parts(request.release.download_url))
            message = "the release could not be fetched from its download link"
            raise ReleaseNotFetchedError(f"{message}: {reason}" if reason else message) from None
        except Exception as error:  # noqa: BLE001 -- plugin lifecycle boundary
            hidden = _link_parts(request.release.download_url)
            raise ActivationError(self._failure(key, "add", error, hidden=hidden)) from None

    def supports_bounded_add(self, key: str) -> bool:
        self._generation(key)
        return True

    def remove_download(self, key: str, handle: DownloadHandle, *, delete_data: bool) -> None:
        self.remove_download_with_timeout(
            key, handle, delete_data=delete_data, timeout=self._channel.limits.call
        )

    def remove_download_with_timeout(
        self, key: str, handle: DownloadHandle, *, delete_data: bool, timeout: float
    ) -> None:
        try:
            self._call(
                key, "remove", (handle,), timeout=timeout, keywords={"delete_data": delete_data}
            )
        except (TimeoutError, PluginStarting):
            raise
        except Exception as error:  # noqa: BLE001 -- plugin lifecycle boundary
            raise ActivationError(self._failure(key, "removal", error)) from None

    def transfers_with_timeout(
        self, key: str, *, timeout: float
    ) -> tuple[DownloadStatus, ...] | None:
        """Every transfer in the client's own category; None when nothing scopes them.

        An adapter without the listing capability answers None too (ADR-0071).
        """

        try:
            return cast(
                tuple[DownloadStatus, ...] | None,
                self._call(key, "transfers", (), timeout=timeout),
            )
        except (TimeoutError, PluginStarting):
            raise
        except Exception as error:  # noqa: BLE001 -- plugin lifecycle boundary
            raise ActivationError(self._failure(key, "listing", error)) from None

    def download_status(
        self, key: str, handle: DownloadHandle, *, details: bool = False
    ) -> DownloadStatus:
        return self.download_status_with_timeout(
            key, handle, details=details, timeout=self._channel.limits.call
        )

    def download_status_with_timeout(
        self, key: str, handle: DownloadHandle, *, details: bool = False, timeout: float
    ) -> DownloadStatus:
        try:
            return cast(
                DownloadStatus,
                self._call(key, "inspect" if details else "status", (handle,), timeout=timeout),
            )
        except (TimeoutError, PluginStarting):
            raise
        except Exception as error:  # noqa: BLE001 -- plugin lifecycle boundary
            raise ActivationError(self._failure(key, "status", error)) from None

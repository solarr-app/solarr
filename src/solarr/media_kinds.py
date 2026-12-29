"""Optional media kinds: the setting that switches one on, and the refusal off gives."""

from __future__ import annotations

import logging
from collections.abc import Callable
from threading import Lock
from typing import Protocol

from solarr.host import WriteCoordinator

__all__ = [
    "MediaKindDisabled",
    "MediaKindRequired",
    "MediaKindSettings",
    "SwitchableKinds",
    "enabled_setting",
    "saved_on",
]

logger = logging.getLogger(__name__)


def enabled_setting(owner: str) -> str:
    """The host setting holding whether ``owner`` is on; unsaved is off."""

    return f"media_kind.enabled.{owner}"


def saved_on(settings: SettingValues, owner: str) -> bool:
    """Whether ``owner`` is saved as on."""

    return settings.get(enabled_setting(owner)) == "true"


class MediaKindDisabled(ValueError):
    """Something new was asked of a media kind that is switched off."""

    code = "media_kind_disabled"

    def __init__(self, label: str) -> None:
        super().__init__(f"{label} are turned off")


class MediaKindRequired(RuntimeError):
    code = "media_kind_required"

    def __init__(self, label: str) -> None:
        super().__init__(f"{label} cannot be turned off")


class SettingValues(Protocol):
    def get(self, key: str) -> str | None: ...

    def set(self, key: str, value: str) -> None: ...


class SwitchableKinds(Protocol):
    @property
    def owners(self) -> tuple[str, ...]: ...

    def optional(self, owner: str) -> bool: ...

    def label(self, owner: str) -> str: ...

    def switch(self, owner: str, *, on: bool) -> None: ...


class MediaKindSettings:
    """The saved switches: read once, then held by the registry that answers for them.

    RSS asks whether a kind is on once per claim, so no question reads the store.
    """

    def __init__(
        self,
        kinds: SwitchableKinds,
        settings: SettingValues,
        writes: WriteCoordinator,
        switched_on: Callable[[str], None],
        switched: Callable[[str], None],
    ) -> None:
        self._kinds = kinds
        self._settings = settings
        self._writes = writes
        self._switched_on = switched_on
        self._switched = switched
        # Keeps what is saved and what is held in one order.
        self._lock = Lock()
        for owner in kinds.owners:
            if kinds.optional(owner) and saved_on(settings, owner):
                kinds.switch(owner, on=True)

    def set_enabled(self, owner: str, enabled: bool) -> None:
        """Switch an optional kind; :class:`LookupError` for an unknown one."""

        if not self._kinds.optional(owner):
            raise MediaKindRequired(self._kinds.label(owner))
        with self._lock:
            self._writes.run(
                lambda: self._settings.set(enabled_setting(owner), "true" if enabled else "false")
            )
            self._kinds.switch(owner, on=enabled)
            logger.info("%s turned %s", self._kinds.label(owner), "on" if enabled else "off")
            if enabled:
                self._switched_on(owner)
        # Outside the lock, and last: whoever reads again reads all of the switch.
        self._switched(owner)

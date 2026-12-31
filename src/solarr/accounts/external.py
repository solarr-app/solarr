"""External media-server sign-in policy, settings, and Quick Connect challenges (ADR-0101)."""

from __future__ import annotations

import logging
import secrets
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass, field
from threading import Lock
from time import monotonic
from typing import Literal, Protocol

from solarr.host import WriteCoordinator
from solarr.transaction import after_commit
from solarr_plugin_api import MediaServerUser

__all__ = [
    "EXTERNAL_AUTO_SIGN_IN_SETTING",
    "MAX_IMPORT_BATCH",
    "QUICK_CONNECT_MAX_ENTRIES",
    "QUICK_CONNECT_TTL",
    "ExternalAuthPolicy",
    "ExternalIdentityProvider",
    "ExternalSignInOption",
    "ExternalSignInSwitch",
    "ExternalUsernameConflictError",
    "ImportCandidate",
    "ImportCandidateStatus",
    "ImportSource",
    "QuickConnectStore",
    "SettingStore",
]

logger = logging.getLogger(__name__)

EXTERNAL_AUTO_SIGN_IN_SETTING = "accounts.external_auto_sign_in"
MAX_IMPORT_BATCH = 100
QUICK_CONNECT_TTL = 600.0
QUICK_CONNECT_MAX_ENTRIES = 256

ImportCandidateStatus = Literal[
    "available",
    "imported",
    "disabled",
    "username_taken",
    "invalid_username",
]


class SettingStore(Protocol):
    def get(self, key: str) -> str | None: ...

    def set(self, key: str, value: str) -> None: ...


class ExternalUsernameConflictError(ValueError):
    """A verified external user's name collides with an existing or invalid Solarr username."""

    def __init__(self, username: str, message: str | None = None) -> None:
        self.username = username
        super().__init__(
            message
            or f"A Solarr account named {username!r} already exists. "
            "Sign in with your Solarr account instead, or ask your admin."
        )


@dataclass(frozen=True, slots=True)
class ExternalSignInOption:
    server_key: str
    name: str
    plugin_display_name: str
    supports_quick_connect: bool


@dataclass(frozen=True, slots=True)
class ImportSource:
    key: str
    name: str
    plugin_id: str
    plugin_display_name: str
    enabled: bool
    status: str


@dataclass(frozen=True, slots=True)
class ImportCandidate:
    id: str
    username: str
    disabled: bool
    status: ImportCandidateStatus
    linked_user_id: int | None = None
    linked_username: str | None = None


class ExternalIdentityProvider(Protocol):
    """What accounts need from configured media servers without importing layer 5."""

    def import_sources(self) -> tuple[ImportSource, ...]: ...

    def is_auth_capable(self, key: str) -> bool: ...

    def supports_quick_connect(self, key: str) -> bool: ...

    def server_name(self, key: str) -> str | None: ...

    def list_users(self, key: str) -> tuple[MediaServerUser, ...]: ...

    def authenticate_user(
        self, key: str, username: str, password: str
    ) -> MediaServerUser | None: ...


class ExternalSignInSwitch:
    """Whether new users on a connected media server may sign in automatically.

    Defaults to on (ADR-0101): only ``"false"`` turns it off. Auto-creation
    itself still runs only while ``requests.enabled`` is on, so connecting a
    media server for cleanup never silently grants ``viewer`` access.
    """

    def __init__(self, settings: SettingStore, writes: WriteCoordinator) -> None:
        self._settings = settings
        self._writes = writes
        self._lock = Lock()
        self._auto_create = settings.get(EXTERNAL_AUTO_SIGN_IN_SETTING) != "false"

    def auto_create(self) -> bool:
        return self._auto_create

    def set_auto_create(self, enabled: bool) -> None:
        def save() -> None:
            self._settings.set(EXTERNAL_AUTO_SIGN_IN_SETTING, "true" if enabled else "false")
            if not after_commit(lambda: self._apply(enabled)):
                self._apply(enabled)

        with self._lock:
            self._writes.run(save)
            logger.info(
                "external first-sign-in account creation turned %s", "on" if enabled else "off"
            )

    def _apply(self, enabled: bool) -> None:
        self._auto_create = enabled


@dataclass(frozen=True, slots=True)
class ExternalAuthPolicy:
    """Collaborators injected into :class:`solarr.accounts.service.AccountService`."""

    servers: ExternalIdentityProvider
    switch: ExternalSignInSwitch


@dataclass(frozen=True, slots=True)
class _PendingChallenge:
    server_key: str
    secret: str = field(repr=False)
    expires_at: float


class QuickConnectStore:
    """Bounded in-memory mapping from opaque challenge IDs to media-server secrets."""

    def __init__(
        self,
        *,
        ttl: float = QUICK_CONNECT_TTL,
        max_entries: int = QUICK_CONNECT_MAX_ENTRIES,
        clock: Callable[[], float] = monotonic,
    ) -> None:
        self._ttl = ttl
        self._max_entries = max_entries
        self._clock = clock
        self._entries: OrderedDict[str, _PendingChallenge] = OrderedDict()
        self._in_flight: set[str] = set()
        self._lock = Lock()

    def _sweep(self, now: float) -> None:
        expired = [key for key, item in self._entries.items() if item.expires_at <= now]
        for key in expired:
            del self._entries[key]
            self._in_flight.discard(key)

    def create(self, server_key: str, secret: str) -> tuple[str, int]:
        now = self._clock()
        challenge_id = secrets.token_urlsafe(32)
        with self._lock:
            self._sweep(now)
            while len(self._entries) >= self._max_entries:
                evicted, _ = self._entries.popitem(last=False)
                self._in_flight.discard(evicted)
            self._entries[challenge_id] = _PendingChallenge(
                server_key=server_key,
                secret=secret,
                expires_at=now + self._ttl,
            )
        return challenge_id, max(1, int(self._ttl))

    def begin_poll(self, challenge_id: str) -> tuple[str, str] | Literal["busy"] | None:
        now = self._clock()
        with self._lock:
            entry = self._entries.get(challenge_id)
            if entry is None:
                return None
            if entry.expires_at <= now:
                del self._entries[challenge_id]
                self._in_flight.discard(challenge_id)
                return None
            if challenge_id in self._in_flight:
                return "busy"
            self._in_flight.add(challenge_id)
            return entry.server_key, entry.secret

    def end_poll(self, challenge_id: str, *, consume: bool = False) -> None:
        with self._lock:
            self._in_flight.discard(challenge_id)
            if consume:
                self._entries.pop(challenge_id, None)

    def peek(self, challenge_id: str) -> tuple[str, str] | None:
        now = self._clock()
        with self._lock:
            entry = self._entries.get(challenge_id)
            if entry is None:
                return None
            if entry.expires_at <= now:
                del self._entries[challenge_id]
                self._in_flight.discard(challenge_id)
                return None
            return entry.server_key, entry.secret

    def consume(self, challenge_id: str) -> tuple[str, str] | None:
        now = self._clock()
        with self._lock:
            self._in_flight.discard(challenge_id)
            entry = self._entries.pop(challenge_id, None)
            if entry is None or entry.expires_at <= now:
                return None
            return entry.server_key, entry.secret

    def discard(self, challenge_id: str) -> None:
        with self._lock:
            self._in_flight.discard(challenge_id)
            self._entries.pop(challenge_id, None)

"""User accounts, built-in roles and browser sessions (ADR-0054).

Authorization reads named permissions, never role names: a call site asks
whether a principal may ``library.manage``, and which roles grant that is
stated once, in :data:`ROLE_PERMISSIONS`. A custom role later is one more
entry there rather than an edit at every route.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import unicodedata
from collections import OrderedDict, deque
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from enum import Enum
from functools import cache
from threading import BoundedSemaphore, Lock
from time import monotonic
from typing import Literal, Protocol, get_args

from solarr.accounts.external import (
    MAX_IMPORT_BATCH,
    ExternalAuthPolicy,
    ExternalSignInOption,
    ExternalUsernameConflictError,
    ImportCandidate,
    ImportCandidateStatus,
    ImportSource,
)
from solarr.host import WriteCoordinator
from solarr_plugin_api import MediaServerUser

__all__ = [
    "ADMIN_PERMISSIONS",
    "EXTERNAL_ROLES",
    "MAX_BULK_USERS",
    "MAX_WEEKLY_LIMIT",
    "ROLES",
    "ROLE_PERMISSIONS",
    "Account",
    "AccountPersistence",
    "AccountService",
    "AllowanceChoice",
    "AllowancePersistence",
    "EffectiveAllowance",
    "InitialAdmin",
    "LastAdminError",
    "LoginAttempt",
    "LoginThrottle",
    "Permission",
    "Principal",
    "RequestAllowance",
    "RequestPolicy",
    "Role",
    "StoredSession",
    "Unstated",
    "generate_setup_code",
    "hash_password",
    "normalize_username",
    "setup_code_matches",
    "username_key",
    "validate_password",
    "verify_password",
]

Permission = Literal[
    "library.read",
    "library.manage",
    "settings.manage",
    "users.manage",
    "discover.browse",
    "requests.own",
    "requests.view",
]
Role = Literal["admin", "editor", "viewer", "requester"]

ROLES: tuple[Role, ...] = get_args(Role)
EXTERNAL_ROLES: tuple[Role, ...] = ("requester", "viewer", "editor")
#: What an administrator and the API key hold: everything but asking for titles
#: as oneself, which is the Requester's alone.
ADMIN_PERMISSIONS: frozenset[Permission] = frozenset(get_args(Permission)) - {"requests.own"}

#: The one place a role becomes permissions.
ROLE_PERMISSIONS: dict[Role, frozenset[Permission]] = {
    "viewer": frozenset({"library.read", "discover.browse"}),
    "editor": frozenset({"library.read", "library.manage", "discover.browse"}),
    "admin": ADMIN_PERMISSIONS,
    "requester": frozenset({"requests.own"}),
}

PASSWORD_MIN_LENGTH = 8
PASSWORD_MAX_LENGTH = 1024
USERNAME_MAX_LENGTH = 64
#: The most a weekly limit can be and still be stored.
MAX_WEEKLY_LIMIT = 2**31 - 1
#: At most this many accounts updated in one bulk request-allowance write.
MAX_BULK_USERS = MAX_IMPORT_BATCH

#: A session nobody has used for this long is gone (ADR-0054 Sessions).
SESSION_IDLE_LIFETIME = timedelta(days=30)
#: Last-use is recorded at most this often, so a browser polling every few
#: seconds is not a database write every few seconds.
SESSION_TOUCH_INTERVAL = timedelta(minutes=1)

# scrypt cost: 128 * N * r bytes of memory (32 MiB at these values).
_SCRYPT_N = 2**15
_SCRYPT_R = 8
_SCRYPT_P = 1
_SALT_BYTES = 16
_KEY_BYTES = 32
# Stored hashes are self-describing, so a verify reads N/r/p from the hash; the
# bound keeps a tampered row from asking for an unbounded allocation.
_SCRYPT_MAX_N = 2**20
# At most this many scrypt computations at once, so a burst of sign-ins costs
# a bounded amount of memory (32 MiB each) rather than one allocation apiece.
_SCRYPT_SLOTS = BoundedSemaphore(4)


class LastAdminError(ValueError):
    """The change would leave the host with no administrator."""


def _now() -> datetime:
    return datetime.now(UTC)


def _b64(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


def _scrypt(password: str, salt: bytes, n: int, r: int, p: int) -> bytes:
    with _SCRYPT_SLOTS:
        return hashlib.scrypt(
            password.encode("utf-8"),
            salt=salt,
            n=n,
            r=r,
            p=p,
            # Twice the working set, so OpenSSL's own bookkeeping never trips it.
            maxmem=2 * 128 * n * r * p + 1024 * 1024,
            dklen=_KEY_BYTES,
        )


def hash_password(password: str) -> str:
    """``scrypt$N$r$p$salt$hash``, salt and hash base64."""

    salt = secrets.token_bytes(_SALT_BYTES)
    digest = _scrypt(password, salt, _SCRYPT_N, _SCRYPT_R, _SCRYPT_P)
    return f"scrypt${_SCRYPT_N}${_SCRYPT_R}${_SCRYPT_P}${_b64(salt)}${_b64(digest)}"


def verify_password(password: str, encoded: str) -> bool:
    """Whether ``password`` produced ``encoded``; a malformed hash never matches."""

    try:
        scheme, n_text, r_text, p_text, salt_text, digest_text = encoded.split("$")
        n, r, p = int(n_text), int(r_text), int(p_text)
        salt = base64.b64decode(salt_text, validate=True)
        expected = base64.b64decode(digest_text, validate=True)
    except ValueError:
        return False
    if scheme != "scrypt" or not (1 < n <= _SCRYPT_MAX_N) or not (0 < r <= 32) or not (0 < p <= 16):
        return False
    try:
        actual = _scrypt(password, salt, n, r, p)
    except ValueError:
        return False
    return hmac.compare_digest(actual, expected)


@cache
def _dummy_hash() -> str:
    """A real hash nobody's password matches, verified for unknown names.

    Verifying against it costs what verifying a real account costs, so the
    time a refusal takes does not say whether the name exists.
    """

    return hash_password(secrets.token_urlsafe(32))


def validate_password(password: str) -> None:
    if not PASSWORD_MIN_LENGTH <= len(password) <= PASSWORD_MAX_LENGTH:
        raise ValueError(
            f"password must be {PASSWORD_MIN_LENGTH} to {PASSWORD_MAX_LENGTH} characters"
        )


def normalize_username(username: str) -> tuple[str, str]:
    """The stored spelling and the case-folded key uniqueness is checked on."""

    name = unicodedata.normalize("NFKC", username).strip()
    if not 1 <= len(name) <= USERNAME_MAX_LENGTH:
        raise ValueError(f"username must be 1 to {USERNAME_MAX_LENGTH} characters")
    if any(unicodedata.category(character).startswith("C") for character in name):
        raise ValueError("username must not contain control characters")
    return name, name.casefold()


def username_key(username: str) -> str | None:
    """The key an account is looked up by, or None for a name no account can have.

    Sign-in, its throttle and the CLI all address accounts through this one
    function, so a spelling that opens an account always lands in that
    account's throttle bucket too. Input far past the limit is refused before
    normalizing it, so an oversized name costs nothing to reject.
    """

    if len(username) > 4 * USERNAME_MAX_LENGTH:
        return None
    try:
        return normalize_username(username)[1]
    except ValueError:
        return None


def _role(value: str) -> Role:
    if value not in ROLES:
        raise ValueError(f"role must be one of {', '.join(ROLES)}")
    return value


def _require_requester(role: str) -> None:
    if role != "requester":
        raise ValueError("requests can only be set for a requester")


_REQUESTS_OFF = "Requests are switched off."


def _digest(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


@dataclass(frozen=True, slots=True)
class Account:
    id: int
    username: str
    role: Role
    created_at: datetime
    updated_at: datetime
    auth_server_key: str | None = None
    external_user_id: str | None = None

    @property
    def is_external(self) -> bool:
        return self.auth_server_key is not None


@dataclass(frozen=True, slots=True)
class RequestAllowance:
    """Whether a requester may ask for one media type, and how often."""

    #: The media type's ``MetadataKind`` value.
    kind: str
    allowed: bool
    #: Requests in a rolling seven days; None is no limit.
    weekly_limit: int | None


@dataclass(frozen=True, slots=True)
class EffectiveAllowance(RequestAllowance):
    """An allowance resolved for a user, noting whether it inherits the host default."""

    inherited: bool = False


class Unstated(Enum):
    """What nobody said, where None means something of its own."""

    LIMIT = "limit"


@dataclass(frozen=True, slots=True)
class AllowanceChoice:
    """An allowance as someone states it. A limit left out keeps the stored one,
    or else is the media type's default, so switching a type off and on again
    never lifts its limit."""

    kind: str
    allowed: bool
    #: None is no limit.
    weekly_limit: int | None | Unstated = Unstated.LIMIT


@dataclass(frozen=True, slots=True)
class InitialAdmin:
    """The first administrator an automated deployment asks ``serve`` to create.

    The password stays out of ``repr`` so no log or traceback can print it.
    """

    username: str
    password: str = field(repr=False)


#: Crockford base32: no I, L, O or U, so a code read off a log is typed right.
_SETUP_CODE_ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"
_SETUP_CODE_READS_AS = str.maketrans({"I": "1", "L": "1", "O": "0"})


def generate_setup_code() -> str:
    """A one-time first-run code: three groups of four, 60 random bits (ADR-0066)."""

    characters = "".join(secrets.choice(_SETUP_CODE_ALPHABET) for _ in range(12))
    return "-".join(characters[start : start + 4] for start in (0, 4, 8))


def _setup_code_form(code: str) -> bytes:
    kept = "".join(character for character in code if character not in " -\t")
    return kept.upper().translate(_SETUP_CODE_READS_AS).encode("utf-8", "surrogatepass")


def setup_code_matches(issued: str, given: str) -> bool:
    """Whether ``given`` is ``issued`` up to case, spaces and hyphens."""

    return hmac.compare_digest(_setup_code_form(issued), _setup_code_form(given))


@dataclass(frozen=True, slots=True)
class StoredSession:
    account: Account
    created_at: datetime
    last_used_at: datetime


@dataclass(frozen=True, slots=True)
class Principal:
    """Who a request is, and what it may do.

    ``user`` is a signed-in account and ``api_key`` a caller presenting the
    host's key (an administrator's permissions). A host with no account yet has no
    principal for its first visitor at all: creating the first administrator
    takes the one-time setup code from the host's log instead (ADR-0066).
    """

    kind: Literal["user", "api_key"]
    permissions: frozenset[Permission]
    account: Account | None = None
    #: The session cookie this principal was read from, if any.
    token: str | None = None
    #: Last use was just recorded, so the cookie's lifetime should be renewed.
    renewed: bool = False

    def allows(self, permission: Permission) -> bool:
        return permission in self.permissions


class AccountPersistence(Protocol):
    def count(self) -> int: ...

    def count_role(self, role: Role) -> int: ...

    def list(self) -> tuple[Account, ...]: ...

    def get(self, user_id: int) -> Account: ...

    def credentials(self, username_key: str) -> tuple[Account, str | None] | None: ...

    def by_external(self, server_key: str, external_user_id: str) -> Account | None: ...

    def servers_with_external_accounts(self) -> frozenset[str]: ...

    def add(
        self, username: str, username_key: str, password_hash: str, role: Role, now: datetime
    ) -> Account: ...

    def add_external(
        self,
        username: str,
        username_key: str,
        auth_server_key: str,
        external_user_id: str,
        role: Role,
        now: datetime,
    ) -> Account: ...

    def link_external(
        self, user_id: int, auth_server_key: str, external_user_id: str, now: datetime
    ) -> Account: ...

    def unlink_external(self, user_id: int, password_hash: str, now: datetime) -> Account: ...

    def rename(self, user_id: int, username: str, username_key: str, now: datetime) -> Account: ...

    def update(
        self, user_id: int, *, role: Role | None, password_hash: str | None, now: datetime
    ) -> Account: ...

    def password_hash(self, user_id: int) -> str | None: ...

    def remove(self, user_id: int) -> None: ...

    def add_session(self, digest: str, user_id: int, now: datetime) -> None: ...

    def session(self, digest: str) -> StoredSession | None: ...

    def touch_session(self, digest: str, now: datetime) -> None: ...

    def remove_session(self, digest: str) -> None: ...

    def remove_sessions(self, user_id: int, *, keeping: str | None = None) -> None: ...

    def remove_idle_sessions(self, before: datetime) -> None: ...


class AllowancePersistence(Protocol):
    def allowances(self, user_id: int) -> tuple[RequestAllowance, ...]: ...

    def set_allowances(self, user_id: int, allowances: Sequence[RequestAllowance]) -> None:
        """Store these media types' allowances; the others keep theirs."""
        ...

    def delete_allowances(self, user_id: int, kinds: Sequence[str] | None = None) -> None:
        """Remove per-user overrides for ``user_id`` (all kinds when ``kinds`` is None)."""
        ...


@dataclass(frozen=True, slots=True)
class RequestPolicy:
    """What accounts need to keep each requester's allowances."""

    store: AllowancePersistence
    #: Every media type an allowance can name, with its current host default weekly limit.
    limits: Mapping[str, int | None] | Callable[[], Mapping[str, int | None]]
    #: Live host defaults for each media type that is on now.
    defaults: Callable[[], Sequence[RequestAllowance]]
    #: Whether requests are switched on for this host.
    enabled: Callable[[], bool] = lambda: True

    def current_limits(self) -> Mapping[str, int | None]:
        if isinstance(self.limits, Mapping):
            return self.limits
        return self.limits()


class AccountService:
    """Accounts and sessions; every write goes through the host's coordinator."""

    def __init__(
        self,
        store: AccountPersistence,
        writes: WriteCoordinator,
        clock: Callable[[], datetime] = _now,
        requests: RequestPolicy | None = None,
        external: ExternalAuthPolicy | None = None,
    ) -> None:
        """Without ``requests`` no allowances are kept: a requester may ask for nothing."""

        self._store = store
        self._writes = writes
        self._clock = clock
        self._requests = requests
        self._external = external

    # --- accounts -----------------------------------------------------------

    def setup_required(self) -> bool:
        return self._store.count() == 0

    def list(self) -> tuple[Account, ...]:
        return self._store.list()

    def get(self, user_id: int) -> Account:
        return self._store.get(user_id)

    def request_allowances(self, account: Account) -> tuple[RequestAllowance, ...] | None:
        """What a requester may ask for, one entry per media type that is on.

        Any media type without a per-user override inherits the live host
        default (ADR-0102). None for another role.
        """

        if account.role != "requester":
            return None
        resolved, _ = self.effective_allowances(account)
        if resolved is None:
            return ()
        return tuple(
            RequestAllowance(entry.kind, entry.allowed, entry.weekly_limit) for entry in resolved
        )

    def kept_allowances(self, account: Account) -> tuple[RequestAllowance, ...] | None:
        """What an account is answered to keep, in use or not.

        A requester's effective allowances, or what a former requester kept as
        custom overrides (which count again once it becomes a requester again).
        None for a non-requester with no stored overrides.
        """

        resolved, _ = self.effective_allowances(account)
        if resolved is None:
            return None
        return tuple(
            RequestAllowance(entry.kind, entry.allowed, entry.weekly_limit) for entry in resolved
        )

    def default_allowances(self) -> tuple[RequestAllowance, ...]:
        """Current host defaults for every media type that is on now."""

        return () if self._requests is None else tuple(self._requests.defaults())

    def effective_allowances(
        self,
        account: Account,
        *,
        stored: Sequence[RequestAllowance] | None = None,
        defaults: Sequence[RequestAllowance] | None = None,
    ) -> tuple[tuple[EffectiveAllowance, ...] | None, bool | None]:
        """Resolved allowances (with ``inherited`` flags) and ``uses_default_requests``.

        ``uses_default_requests`` is derived across *all* stored rows for the
        account (including disabled media kinds): ``True`` for a requester with
        zero stored overrides, ``False`` when any stored override exists, and
        ``None`` for a non-requester with zero stored overrides.
        """

        if self._requests is None:
            if account.role == "requester":
                return (), True
            return None, None
        raw_stored = (
            self._requests.store.allowances(account.id) if stored is None else tuple(stored)
        )
        has_overrides = bool(raw_stored)
        if account.role != "requester" and not has_overrides:
            return None, None
        held = {entry.kind: entry for entry in raw_stored}
        active_defaults = self._requests.defaults() if defaults is None else defaults
        resolved = tuple(
            EffectiveAllowance(
                override.kind, override.allowed, override.weekly_limit, inherited=False
            )
            if (override := held.get(default.kind)) is not None
            else EffectiveAllowance(
                default.kind, default.allowed, default.weekly_limit, inherited=True
            )
            for default in active_defaults
        )
        return resolved, (not has_overrides)

    def find(self, username: str) -> Account | None:
        key = username_key(username)
        if key is None:
            return None
        found = self._store.credentials(key)
        return None if found is None else found[0]

    def _requests_enabled(self) -> bool:
        return self._requests is None or self._requests.enabled()

    def create(
        self,
        username: str,
        password: str,
        role: str,
        *,
        first_only: bool = False,
        requests: Sequence[RequestAllowance | AllowanceChoice] | None = None,
    ) -> Account:
        """Add one account; the host's first account must be an administrator.

        ``first_only`` refuses unless no account exists yet, checked inside the
        same critical section that writes, so two first visitors (or a visitor
        and the startup seeding) racing each other cannot both create one.
        """

        name, key = normalize_username(username)
        chosen = _role(role)
        validate_password(password)
        if (chosen == "requester" or requests is not None) and not self._requests_enabled():
            raise ValueError(_REQUESTS_OFF)
        if requests is not None:
            self._check_allowances(requests)
            _require_requester(chosen)
        encoded = hash_password(password)

        def add() -> Account:
            if (chosen == "requester" or requests is not None) and not self._requests_enabled():
                raise ValueError(_REQUESTS_OFF)
            empty = self._store.count() == 0
            if first_only and not empty:
                raise PermissionError("this host already has an account")
            if empty and chosen != "admin":
                raise ValueError("the first account must be an admin")
            if self._store.credentials(key) is not None:
                raise FileExistsError("an account with this username already exists")
            account = self._store.add(name, key, encoded, chosen, self._clock())
            if chosen == "requester":
                self._keep_allowances(account.id, requests)
            return account

        return self._writes.run(add)

    def seed_first_admin(self, username: str, password: str) -> Account | None:
        """Create the first administrator unless any account exists (ADR-0066).

        For automated deployments: None when the host already has an account,
        including one created a moment ago by a first visitor racing the seed.
        """

        if not self.setup_required():
            return None
        try:
            return self.create(username, password, "admin", first_only=True)
        except PermissionError:
            return None

    def update(
        self,
        user_id: int,
        *,
        role: str | None = None,
        password: str | None = None,
        keeping: str | None = None,
        requests: Sequence[RequestAllowance | AllowanceChoice] | None = None,
        reset_request_kinds: Sequence[str] | None = None,
        reset_all_requests: bool = False,
    ) -> Account:
        """Change a role, password, and/or request allowances.

        ``requests`` upserts overrides for the media types it names;
        ``reset_request_kinds`` deletes overrides for the media types it names;
        ``reset_all_requests`` deletes every stored override (including disabled
        kinds) so the account inherits all host defaults. Allowance-only edits
        and resets sign nobody out.

        ``keeping`` is the caller's own session token when it is this account
        changing itself, so the person making the change stays signed in. An
        account becoming a requester keeps no session, that one included: a
        page open on the library must not live on.
        """

        chosen = None if role is None else _role(role)
        has_request_mutation = (
            requests is not None or reset_request_kinds is not None or reset_all_requests
        )
        if has_request_mutation and not self._requests_enabled():
            raise ValueError(_REQUESTS_OFF)
        if has_request_mutation:
            self._check_allowance_mutation(
                requests,
                reset_request_kinds=reset_request_kinds,
                reset_all_requests=reset_all_requests,
            )
        encoded = None
        if password is not None:
            validate_password(password)
            encoded = hash_password(password)

        def change() -> Account:
            current = self._store.get(user_id)
            if current.is_external and chosen == "admin":
                raise ValueError(
                    "an account that signs in through a media server cannot be an admin"
                )
            if current.is_external and password is not None:
                raise ValueError("use unlink to switch this account to a local password")
            if (
                has_request_mutation or (chosen == "requester" and current.role != "requester")
            ) and not self._requests_enabled():
                raise ValueError(_REQUESTS_OFF)
            if (
                chosen is not None
                and current.role == "admin"
                and chosen != "admin"
                and self._store.count_role("admin") <= 1
            ):
                raise LastAdminError("the last admin cannot be demoted")
            after = chosen or current.role
            if has_request_mutation:
                _require_requester(after)
            if chosen is None and encoded is None and not has_request_mutation:
                return current
            # These writes are one transaction: a failure leaves the
            # password and its sessions as they were, never the old sessions
            # open beside a new password.
            narrowed = chosen == "requester" and current.role != "requester"
            if chosen is not None or encoded is not None:
                kept = None if narrowed else self._own(keeping, user_id)
                self._store.remove_sessions(user_id, keeping=kept)
            if after == "requester" and has_request_mutation:
                self._keep_allowances(
                    user_id,
                    requests,
                    reset_kinds=reset_request_kinds,
                    reset_all=reset_all_requests,
                )
            return self._store.update(
                user_id, role=chosen, password_hash=encoded, now=self._clock()
            )

        return self._writes.run(change)

    def bulk_update_requests(
        self,
        user_ids: Sequence[int],
        *,
        requests: Sequence[RequestAllowance | AllowanceChoice] | None = None,
        reset_request_kinds: Sequence[str] | None = None,
        reset_all_requests: bool = False,
    ) -> tuple[Account, ...]:
        """Atomically update or reset request allowances for multiple requesters.

        Never revokes sessions. Rejects the entire batch if requests are off,
        any target account does not exist, or any target is not a requester.
        """

        ids = tuple(dict.fromkeys(user_ids))
        if not ids:
            raise ValueError("choose at least one requester to update")
        if len(ids) > MAX_BULK_USERS:
            raise ValueError(f"at most {MAX_BULK_USERS} users can be updated at once")
        if not self._requests_enabled():
            raise ValueError(_REQUESTS_OFF)
        if not (requests or reset_request_kinds or reset_all_requests):
            raise ValueError("choose at least one allowance change or reset")
        self._check_allowance_mutation(
            requests,
            reset_request_kinds=reset_request_kinds,
            reset_all_requests=reset_all_requests,
        )

        def apply_batch() -> tuple[Account, ...]:
            if not self._requests_enabled():
                raise ValueError(_REQUESTS_OFF)
            accounts = [self._store.get(user_id) for user_id in ids]
            for account in accounts:
                if account.role != "requester":
                    raise ValueError(
                        f"requests can only be set for a requester ({account.username} is {account.role})"
                    )
            now = self._clock()
            updated: list[Account] = []
            for account in accounts:
                self._keep_allowances(
                    account.id,
                    requests,
                    reset_kinds=reset_request_kinds,
                    reset_all=reset_all_requests,
                )
                updated.append(
                    self._store.update(account.id, role=None, password_hash=None, now=now)
                )
            return tuple(updated)

        return self._writes.run(apply_batch)

    def _check_allowance_mutation(
        self,
        allowances: Sequence[RequestAllowance | AllowanceChoice] | None,
        *,
        reset_request_kinds: Sequence[str] | None,
        reset_all_requests: bool,
    ) -> None:
        if reset_all_requests and (allowances is not None or reset_request_kinds is not None):
            raise ValueError("cannot combine reset_all_requests with per-kind allowance changes")
        kinds = {} if self._requests is None else self._requests.current_limits()
        allowance_kinds: set[str] = set()
        if allowances is not None:
            self._check_allowances(allowances)
            allowance_kinds = {entry.kind for entry in allowances}
        if reset_request_kinds is not None:
            seen_reset: set[str] = set()
            for kind in reset_request_kinds:
                if kind not in kinds:
                    raise ValueError(f"unknown media type: {kind!r}")
                if kind in seen_reset:
                    raise ValueError("a media type may be listed once")
                if kind in allowance_kinds:
                    raise ValueError(
                        f"cannot both set and reset allowances for media type {kind!r}"
                    )
                seen_reset.add(kind)

    def _check_allowances(self, allowances: Sequence[RequestAllowance | AllowanceChoice]) -> None:
        kinds = {} if self._requests is None else self._requests.current_limits()
        named: set[str] = set()
        for entry in allowances:
            if entry.kind not in kinds:
                raise ValueError(f"unknown media type: {entry.kind!r}")
            if entry.kind in named:
                raise ValueError("a media type may be listed once")
            limit = entry.weekly_limit
            if isinstance(limit, int) and not 1 <= limit <= MAX_WEEKLY_LIMIT:
                raise ValueError(f"a weekly limit is 1 to {MAX_WEEKLY_LIMIT}, or null for no limit")
            named.add(entry.kind)

    def _keep_allowances(
        self,
        user_id: int,
        given: Sequence[RequestAllowance | AllowanceChoice] | None,
        *,
        reset_kinds: Sequence[str] | None = None,
        reset_all: bool = False,
    ) -> None:
        """Apply explicit allowance overrides or resets inside the account write.

        When ``given`` is None and no reset is requested, nothing is written so
        the account continues inheriting live host defaults (ADR-0102).
        """

        policy = self._requests
        if policy is None:
            return
        if reset_all:
            policy.store.delete_allowances(user_id)
            return
        if reset_kinds:
            policy.store.delete_allowances(user_id, reset_kinds)
        if not given:
            return
        stored = {entry.kind: entry for entry in policy.store.allowances(user_id)}
        limits = policy.current_limits()
        chosen: dict[str, RequestAllowance] = {}
        for entry in given:
            limit = entry.weekly_limit
            if isinstance(limit, Unstated):
                held = stored.get(entry.kind)
                limit = limits[entry.kind] if held is None else held.weekly_limit
            chosen[entry.kind] = RequestAllowance(entry.kind, entry.allowed, limit)
        if chosen:
            policy.store.set_allowances(user_id, tuple(chosen.values()))

    def remove(self, user_id: int) -> None:
        def drop() -> None:
            current = self._store.get(user_id)
            if current.role == "admin" and self._store.count_role("admin") <= 1:
                raise LastAdminError("the last admin cannot be removed")
            self._store.remove_sessions(user_id)
            self._store.remove(user_id)

        self._writes.run(drop)

    def change_own_password(
        self, user_id: int, current_password: str, new_password: str, *, keeping: str | None
    ) -> None:
        expected_hash = self._store.password_hash(user_id)
        if expected_hash is None:
            raise ValueError(
                "this account signs in through a media server; change your password there"
            )
        if not verify_password(current_password, expected_hash):
            raise PermissionError("current password is incorrect")
        validate_password(new_password)
        encoded = hash_password(new_password)

        def change() -> None:
            try:
                stored_hash = self._store.password_hash(user_id)
            except LookupError:
                raise PermissionError("current password is incorrect") from None
            if stored_hash is None or stored_hash != expected_hash:
                raise PermissionError("current password is incorrect")
            kept: str | None = None
            if keeping is not None:
                kept = self._own(keeping, user_id)
                if kept is None:
                    raise PermissionError("session is no longer active")
            self._store.remove_sessions(user_id, keeping=kept)
            self._store.update(user_id, role=None, password_hash=encoded, now=self._clock())

        self._writes.run(change)

    def authenticate(self, username: str, password: str) -> Account | None:
        """The account these credentials open, or None — never which part was wrong."""

        verified = self._verify(username, password)
        return None if verified is None else verified[0]

    def sign_in(self, username: str, password: str) -> tuple[Account, str] | None:
        """Open a session for these credentials: the account and its token, or None.

        The password is checked outside the write lock, since scrypt is slow, so
        a password change or account removal can commit after the check. The
        session is added under the lock only if the stored hash is still the one
        that was verified; otherwise these credentials no longer open the account
        and a session added now would outlive the change that revoked it.
        """

        verified = self._verify(username, password)
        if verified is None:
            return None
        account, encoded = verified
        token = secrets.token_urlsafe(32)
        now = self._clock()

        def add() -> bool:
            try:
                current = self._store.password_hash(account.id)
            except LookupError:
                return False
            if current is None or current != encoded:
                return False
            self._store.remove_idle_sessions(now - SESSION_IDLE_LIFETIME)
            self._store.add_session(_digest(token), account.id, now)
            return True

        return (account, token) if self._writes.run(add) else None

    def _verify(self, username: str, password: str) -> tuple[Account, str] | None:
        key = username_key(username)
        found = None if key is None else self._store.credentials(key)
        if found is None or found[1] is None or len(password) > PASSWORD_MAX_LENGTH:
            verify_password(password[:PASSWORD_MAX_LENGTH], _dummy_hash())
            return None
        return (found[0], found[1]) if verify_password(password, found[1]) else None

    # --- external accounts (ADR-0101) ---------------------------------------

    def auto_create_enabled(self) -> bool:
        return self._external is not None and self._external.switch.auto_create()

    def set_auto_create(self, enabled: bool) -> bool:
        if self._external is None:
            raise ValueError("external sign-in is not configured")
        self._external.switch.set_auto_create(enabled)
        return self._external.switch.auto_create()

    def auto_create_active(self) -> bool:
        return self.auto_create_enabled() and self._requests_enabled()

    def server_display_name(self, server_key: str | None) -> str | None:
        if server_key is None or self._external is None:
            return None
        return self._external.servers.server_name(server_key)

    def server_available(self, server_key: str | None) -> bool:
        if server_key is None or self._external is None:
            return False
        return self._external.servers.is_auth_capable(server_key)

    def import_sources(self) -> tuple[ImportSource, ...]:
        if self._external is None:
            return ()
        return self._external.servers.import_sources()

    def external_sign_in_options(self) -> tuple[ExternalSignInOption, ...]:
        """Enabled auth-capable servers shown on sign-in; strictly local (no network calls)."""

        if self._external is None:
            return ()
        linked_servers = self._store.servers_with_external_accounts()
        auto_on = self.auto_create_active()
        options = [
            ExternalSignInOption(
                server_key=source.key,
                name=source.name,
                plugin_display_name=source.plugin_display_name,
                supports_quick_connect=self._external.servers.supports_quick_connect(source.key),
            )
            for source in self._external.servers.import_sources()
            if source.enabled and (auto_on or source.key in linked_servers)
        ]
        options.sort(key=lambda item: (item.name.casefold(), item.server_key))
        return tuple(options)

    def is_external_sign_in_allowed(self, server_key: str) -> bool:
        if self._external is None:
            return False
        if server_key in self._store.servers_with_external_accounts():
            return self._external.servers.is_auth_capable(server_key)
        return self.auto_create_active() and self._external.servers.is_auth_capable(server_key)

    def import_candidates(self, server_key: str) -> tuple[ImportCandidate, ...]:
        if self._external is None:
            raise ValueError("external sign-in is not configured")
        remote_users = self._external.servers.list_users(server_key)
        existing = self._store.list()
        linked = {
            user.external_user_id: user
            for user in existing
            if user.auth_server_key == server_key and user.external_user_id is not None
        }
        taken_keys = {k for user in existing if (k := username_key(user.username)) is not None}
        candidates: list[ImportCandidate] = []
        for remote in remote_users:
            if (matched := linked.get(remote.id)) is not None:
                status: ImportCandidateStatus = "imported"
                candidates.append(
                    ImportCandidate(
                        remote.id,
                        remote.username,
                        remote.disabled,
                        status,
                        linked_user_id=matched.id,
                        linked_username=matched.username,
                    )
                )
                continue
            if remote.disabled:
                candidates.append(ImportCandidate(remote.id, remote.username, True, "disabled"))
                continue
            try:
                _name, key = normalize_username(remote.username)
            except ValueError:
                candidates.append(
                    ImportCandidate(remote.id, remote.username, False, "invalid_username")
                )
                continue
            if key in taken_keys:
                candidates.append(
                    ImportCandidate(remote.id, remote.username, False, "username_taken")
                )
                continue
            candidates.append(ImportCandidate(remote.id, remote.username, False, "available"))
        return tuple(candidates)

    def import_external(
        self,
        server_key: str,
        external_user_ids: Sequence[str],
        *,
        role: str | None = None,
        requests: Sequence[RequestAllowance | AllowanceChoice] | None = None,
    ) -> tuple[Account, ...]:
        if self._external is None:
            raise ValueError("external sign-in is not configured")
        ids = tuple(dict.fromkeys(entry.strip() for entry in external_user_ids if entry.strip()))
        if not ids:
            raise ValueError("choose at least one user to import")
        if len(ids) > MAX_IMPORT_BATCH:
            raise ValueError(f"at most {MAX_IMPORT_BATCH} users can be imported at once")
        chosen_role: Role
        if role is None:
            chosen_role = "requester" if self._requests_enabled() else "viewer"
        else:
            if role not in EXTERNAL_ROLES:
                raise ValueError("imported accounts must be requester, viewer or editor")
            chosen_role = role
        if (chosen_role == "requester" or requests is not None) and not self._requests_enabled():
            raise ValueError(_REQUESTS_OFF)
        if requests is not None:
            self._check_allowances(requests)
            _require_requester(chosen_role)
        remote_users = self._external.servers.list_users(server_key)
        by_id = {user.id: user for user in remote_users}

        def add_batch() -> tuple[Account, ...]:
            if (
                chosen_role == "requester" or requests is not None
            ) and not self._requests_enabled():
                raise ValueError(_REQUESTS_OFF)
            if self._store.count() == 0:
                raise ValueError("the first account must be an admin")
            existing = self._store.list()
            linked_ids = {
                user.external_user_id
                for user in existing
                if user.auth_server_key == server_key and user.external_user_id is not None
            }
            taken_keys = {k for user in existing if (k := username_key(user.username)) is not None}
            validated: list[tuple[str, str, str]] = []
            for ext_id in ids:
                remote = by_id.get(ext_id)
                if remote is None:
                    raise LookupError(f"unknown media server user: {ext_id!r}")
                if remote.disabled:
                    raise ValueError(f"user {remote.username!r} is disabled on the media server")
                if ext_id in linked_ids:
                    raise FileExistsError(f"user {remote.username!r} is already imported")
                name, key = normalize_username(remote.username)
                if key in taken_keys:
                    raise FileExistsError(f"an account named {name!r} already exists in Solarr")
                taken_keys.add(key)
                validated.append((ext_id, name, key))
            now = self._clock()
            created: list[Account] = []
            for ext_id, name, key in validated:
                account = self._store.add_external(name, key, server_key, ext_id, chosen_role, now)
                if chosen_role == "requester":
                    self._keep_allowances(account.id, requests)
                created.append(account)
            return tuple(created)

        return self._writes.run(add_batch)

    def link_external(self, user_id: int, server_key: str, external_user_id: str) -> Account:
        if self._external is None:
            raise ValueError("external sign-in is not configured")
        ext_id = external_user_id.strip()
        if not ext_id:
            raise ValueError("external user ID is required")
        remote_users = self._external.servers.list_users(server_key)
        remote = next((user for user in remote_users if user.id == ext_id), None)
        if remote is None:
            raise LookupError(f"unknown media server user: {ext_id!r}")
        if remote.disabled:
            raise ValueError(f"user {remote.username!r} is disabled on the media server")

        def link() -> Account:
            current = self._store.get(user_id)
            if current.role == "admin":
                raise ValueError("an admin account cannot be linked to a media server")
            if current.is_external:
                raise ValueError("this account is already linked to a media server")
            if self._store.by_external(server_key, ext_id) is not None:
                raise FileExistsError("this media server user is already linked to another account")
            self._store.remove_sessions(user_id)
            return self._store.link_external(user_id, server_key, ext_id, self._clock())

        return self._writes.run(link)

    def unlink_external(self, user_id: int, password: str) -> Account:
        validate_password(password)
        encoded = hash_password(password)

        def unlink() -> Account:
            current = self._store.get(user_id)
            if not current.is_external:
                raise ValueError("this account already uses a local password")
            self._store.remove_sessions(user_id)
            return self._store.unlink_external(user_id, encoded, self._clock())

        return self._writes.run(unlink)

    def sign_in_external(
        self, server_key: str, username: str, password: str
    ) -> tuple[Account, str] | None:
        if len(password) > PASSWORD_MAX_LENGTH:
            verify_password(password[:PASSWORD_MAX_LENGTH], _dummy_hash())
            return None
        if self._external is None:
            verify_password(password[:PASSWORD_MAX_LENGTH], _dummy_hash())
            return None
        has_linked = server_key in self._store.servers_with_external_accounts()
        if not has_linked and not (
            self.auto_create_active() and self._external.servers.is_auth_capable(server_key)
        ):
            verify_password(password[:PASSWORD_MAX_LENGTH], _dummy_hash())
            return None
        remote_user = self._external.servers.authenticate_user(server_key, username, password)
        if remote_user is None:
            return None
        return self.complete_external_sign_in(server_key, remote_user)

    def complete_external_sign_in(
        self, server_key: str, remote_user: MediaServerUser
    ) -> tuple[Account, str] | None:
        if remote_user.disabled:
            return None
        token = secrets.token_urlsafe(32)
        now = self._clock()

        def finish() -> Account | None:
            existing = self._store.by_external(server_key, remote_user.id)
            if existing is not None:
                if existing.role == "admin":
                    return None
                account = existing
                if remote_user.username != existing.username:
                    try:
                        new_name, new_key = normalize_username(remote_user.username)
                    except ValueError:
                        new_name, new_key = "", ""
                    if new_name:
                        collision = self._store.credentials(new_key)
                        if collision is None or collision[0].id == existing.id:
                            account = self._store.rename(existing.id, new_name, new_key, now)
                self._store.remove_idle_sessions(now - SESSION_IDLE_LIFETIME)
                self._store.add_session(_digest(token), account.id, now)
                return account
            if not self.auto_create_active() or self._store.count() == 0:
                return None
            try:
                name, key = normalize_username(remote_user.username)
            except ValueError:
                raise ExternalUsernameConflictError(
                    remote_user.username,
                    "Your media server username cannot be used in Solarr. Ask your admin.",
                ) from None
            if self._store.credentials(key) is not None:
                raise ExternalUsernameConflictError(name)
            account = self._store.add_external(
                name, key, server_key, remote_user.id, "requester", now
            )
            self._keep_allowances(account.id, None)
            self._store.remove_idle_sessions(now - SESSION_IDLE_LIFETIME)
            self._store.add_session(_digest(token), account.id, now)
            return account

        account = self._writes.run(finish)
        return None if account is None else (account, token)

    def _own(self, token: str | None, user_id: int) -> str | None:
        if token is None:
            return None
        stored = self._store.session(_digest(token))
        return _digest(token) if stored is not None and stored.account.id == user_id else None

    # --- sessions -----------------------------------------------------------

    def open_session(self, user_id: int) -> str:
        token = secrets.token_urlsafe(32)
        now = self._clock()

        def add() -> None:
            self._store.remove_idle_sessions(now - SESSION_IDLE_LIFETIME)
            self._store.add_session(_digest(token), user_id, now)

        self._writes.run(add)
        return token

    def close_session(self, token: str) -> None:
        digest = _digest(token)
        self._writes.run(lambda: self._store.remove_session(digest))

    def principal(self, token: str) -> Principal | None:
        """The principal a session cookie names, or None when it names nothing live."""

        digest = _digest(token)
        now = self._clock()
        stored = self._store.session(digest)
        if stored is None:
            return None
        if now - stored.last_used_at > SESSION_IDLE_LIFETIME:
            self._writes.run(lambda: self._store.remove_session(digest))
            return None
        renewed = now - stored.last_used_at >= SESSION_TOUCH_INTERVAL
        if renewed:
            self._writes.run(lambda: self._store.touch_session(digest, now))
        return Principal(
            "user",
            ROLE_PERMISSIONS[stored.account.role],
            stored.account,
            token,
            renewed,
        )


@dataclass(frozen=True, slots=True)
class LoginAttempt:
    """One sign-in held against its keys while its password is checked."""

    keys: tuple[str, ...]
    at: float


class LoginThrottle:
    """Failed sign-ins per key in a sliding window, in memory (ADR-0054).

    Keys are opaque strings: the caller counts a client address and a
    username separately. :meth:`reserve` is the hard pre-check — it counts an
    attempt as a failure before its password is checked, so parallel requests
    cannot all slip under the limit, and :meth:`release` takes it back when
    the attempt succeeds. :meth:`fail` records a failure after the fact for
    keys that must never stop a correct password.

    Keys are stored as digests, expired ones are swept once a window, and the
    number kept is capped, so the table stays small whatever callers send.
    """

    def __init__(
        self,
        limit: int = 10,
        window: float = 600.0,
        clock: Callable[[], float] = monotonic,
        max_keys: int = 10_000,
    ) -> None:
        self._limit = limit
        self._window = window
        self._clock = clock
        self._max_keys = max_keys
        self._failures: OrderedDict[bytes, deque[float]] = OrderedDict()
        self._swept_at = clock()
        self._lock = Lock()

    @staticmethod
    def _slot(key: str) -> bytes:
        return hashlib.sha256(key.encode("utf-8", "surrogatepass")).digest()

    def _recent(self, slot: bytes, now: float) -> deque[float]:
        failures = self._failures.get(slot)
        if failures is None:
            return deque()
        while failures and now - failures[0] >= self._window:
            failures.popleft()
        if not failures:
            del self._failures[slot]
        return failures

    def _wait(self, failures: deque[float], now: float) -> float | None:
        if len(failures) < self._limit:
            return None
        return failures[len(failures) - self._limit] + self._window - now

    @staticmethod
    def _seconds(waits: Sequence[float]) -> int | None:
        return None if not waits else max(1, int(max(waits) + 0.999))

    def _record(self, slot: bytes, now: float) -> None:
        self._failures.setdefault(slot, deque()).append(now)
        self._failures.move_to_end(slot)
        if now - self._swept_at >= self._window:
            self._swept_at = now
            for stale in list(self._failures):
                self._recent(stale, now)
        while len(self._failures) > self._max_keys:
            self._failures.popitem(last=False)

    def retry_after(self, keys: Sequence[str]) -> int | None:
        """Seconds until every key is under its limit again, or None if none is over."""

        now = self._clock()
        with self._lock:
            waits = [
                wait
                for key in keys
                if (wait := self._wait(self._recent(self._slot(key), now), now)) is not None
            ]
        return self._seconds(waits)

    def reserve(self, keys: Sequence[str]) -> LoginAttempt | int:
        """Hold one attempt against every key, or the seconds to wait if any is full."""

        now = self._clock()
        with self._lock:
            slots = [self._slot(key) for key in keys]
            waits = [
                wait
                for slot in slots
                if (wait := self._wait(self._recent(slot, now), now)) is not None
            ]
            seconds = self._seconds(waits)
            if seconds is not None:
                return seconds
            for slot in slots:
                self._record(slot, now)
        return LoginAttempt(tuple(keys), now)

    def release(self, attempt: LoginAttempt) -> None:
        """Take back a reservation whose attempt succeeded."""

        with self._lock:
            for key in attempt.keys:
                failures = self._failures.get(self._slot(key))
                if failures is not None and attempt.at in failures:
                    failures.remove(attempt.at)

    def fail(self, keys: Sequence[str]) -> int | None:
        """Record a failure; the seconds to wait if a key was already full before it."""

        now = self._clock()
        with self._lock:
            waits: list[float] = []
            for key in keys:
                slot = self._slot(key)
                wait = self._wait(self._recent(slot, now), now)
                if wait is not None:
                    waits.append(wait)
                self._record(slot, now)
        return self._seconds(waits)

    def clear(self, key: str) -> None:
        with self._lock:
            self._failures.pop(self._slot(key), None)

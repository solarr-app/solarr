"""A person asks for a title: the rules, the one write and the search after it.

A request changes the library on behalf of someone who may not see it. The
source is asked first, with no lock held. Permission, limit, the title itself,
its monitoring and the recorded rows then change in one host write, so that all
of it happens or none. Inside it the order is: permission and media type, the
parts by the source's list, the parts already requested, allowance and
defaults; then the held title and whether what is asked is there already, which
a person at their limit learns too; then the limit, and only after it why the
title cannot be requested. A refusal for what is already there says so; every
other one about a title reads the same to the person. Each reason goes to the
log.
"""

from __future__ import annotations

import logging
from collections import OrderedDict
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from threading import Lock, Thread
from typing import Literal, Protocol

from sqlalchemy.exc import SQLAlchemyError

from solarr.accounts.service import (
    ROLE_PERMISSIONS,
    Account,
    AccountService,
    Principal,
    RequestAllowance,
)
from solarr.acquisition.availability import AvailabilityGate
from solarr.acquisition.search_operations import SearchBusyError
from solarr.acquisition.upgrades import ItemFileService
from solarr.files.item_state import live_items, unreleased_items, whole_files
from solarr.host import WriteCoordinator
from solarr.library.artwork import fanart_url_of
from solarr.library.discovery import DiscoveryService, ResolvedTitle
from solarr.library.media_types import MediaKindDisabled, MediaTypeDescriptor, MediaTypeRegistry
from solarr.library.service import LibraryDetailService
from solarr.log_text import strip_urls
from solarr.media import LibraryTarget, RequestableModule, requestable_module
from solarr.media.presentation import presented_items
from solarr.plugins.metadata import AnswerCache, MetadataProviderService, UnservedNamespace
from solarr.plugins.registry import ActivationError
from solarr.queue import AcquisitionRecord
from solarr.requests.identity import CannotTell, HeldTitleFinder
from solarr.requests.settings import RequestDefaults, RequestDefaultSettings
from solarr.storage.requests import NewRequest, RequestStore, TitleRequest, sharing_an_id
from solarr_plugin_api import (
    MetadataBridgeResult,
    MetadataIdentifier,
    MetadataImage,
    MetadataLookup,
    MetadataResult,
)

__all__ = [
    "BRIDGED_IDS_HELD",
    "BridgeIdentifierCache",
    "RefusalCode",
    "Remaining",
    "RequestOverrides",
    "RequestRefused",
    "RequestService",
    "ResolvedRequestable",
    "SourceUnavailable",
    "resolve_requestable",
]

logger = logging.getLogger(__name__)

RefusalCode = Literal[
    "not_requestable",
    "not_set_up",
    "kind_not_allowed",
    "limit_reached",
    "already_available",
    "requests_off",
]

#: How long a request counts against its limit.
LIMIT_WINDOW = timedelta(days=7)

#: Bridged (source -> native) identifier pairs held in memory.
BRIDGED_IDS_HELD = 2048

#: How a source normally fails: not set up, not answering, or answering nonsense.
_SOURCE_FAILURES = (ActivationError, LookupError, ValueError, OSError)


class SourceUnavailable(Exception):
    """A source failed or is not set up. Says nothing of why; the log does."""

    def __init__(self, *, reason: str = "") -> None:
        super().__init__("the source is not available")
        self.reason = reason


class BridgeIdentifierCache:
    """Bounded LRU mapping ``(kind, source_id)`` to the resolved native identifier."""

    def __init__(self, *, size: int = BRIDGED_IDS_HELD) -> None:
        self._size = size
        self._guard = Lock()
        self._entries: OrderedDict[tuple[str, MetadataIdentifier], MetadataIdentifier] = (
            OrderedDict()
        )

    def get(self, kind: str, identifier: MetadataIdentifier) -> MetadataIdentifier | None:
        with self._guard:
            found = self._entries.get((kind, identifier))
            if found is not None:
                self._entries.move_to_end((kind, identifier))
            return found

    def put(self, kind: str, source: MetadataIdentifier, native: MetadataIdentifier) -> None:
        if self._size <= 0 or source == native:
            return
        with self._guard:
            self._entries[kind, source] = native
            self._entries.move_to_end((kind, source))
            while len(self._entries) > self._size:
                self._entries.popitem(last=False)


@dataclass(frozen=True, slots=True)
class ResolvedRequestable:
    """Outcome of resolving a requestable title directly or via an identifier bridge."""

    provider_key: str | None
    native_identifier: MetadataIdentifier | None
    metadata: MetadataResult | None
    bridge_summary: MetadataBridgeResult | None = None

    @property
    def requestable(self) -> bool:
        return self.metadata is not None and self.native_identifier is not None


def _overlay_bridge_media(metadata: MetadataResult, bridge: MetadataBridgeResult) -> MetadataResult:
    """Overlay only missing fanart and trailer_id; never merge identifiers."""

    images = metadata.images
    if not fanart_url_of(metadata):
        bridge_fanart = next(
            (image.remote_url for image in bridge.images if image.kind == "fanart"), ""
        )
        if bridge_fanart:
            images = (*images, MetadataImage("fanart", bridge_fanart))
    trailer_id = metadata.trailer_id or bridge.trailer_id
    if images is metadata.images and trailer_id == metadata.trailer_id:
        return metadata
    return replace(metadata, images=images, trailer_id=trailer_id)


def _source_unavailable(doing: str, error: Exception) -> SourceUnavailable:
    return SourceUnavailable(
        reason=f"{doing} failed: {type(error).__name__}: {strip_urls(str(error))}"
    )


def resolve_requestable(
    providers: MetadataProviderService,
    descriptor: MediaTypeDescriptor,
    identifier: MetadataIdentifier,
    *,
    answers: AnswerCache | None,
    bridge_cache: BridgeIdentifierCache,
) -> ResolvedRequestable | None:
    """Resolve a requestable title natively, or bridge an unserved namespace.

    Tries ``resolve_with_provider`` first and invokes ``bridge_identifier`` only
    on ``UnservedNamespace``. When bridged to a native identifier, keeps the
    native provider's instance key, overlays only missing ``fanart`` and
    ``trailer_id`` (never merging identifiers), and records ``source -> native``
    in ``bridge_cache``. Returns a read-only ``MetadataBridgeResult`` when
    bridged with no native catalog match, ``None`` when unknown, and raises
    :class:`SourceUnavailable` on provider failure.
    """

    kind = descriptor.metadata_kind
    named = f"{kind.value} {identifier.namespace}:{identifier.value!r}"
    lookup = MetadataLookup(kind, identifier)
    try:
        provider_key, metadata = providers.resolve_with_provider(lookup, answers=answers)
    except UnservedNamespace:
        pass
    except _SOURCE_FAILURES as error:
        raise _source_unavailable(f"looking up {named}", error) from None
    else:
        if metadata is None:
            return None
        return ResolvedRequestable(provider_key, identifier, metadata)

    try:
        bridge = providers.bridge_identifier(lookup, answers=answers)
    except _SOURCE_FAILURES as error:
        raise _source_unavailable(f"bridging {named}", error) from None
    if bridge is None:
        return None

    for candidate in bridge.identifiers:
        if candidate == identifier:
            continue
        candidate_lookup = MetadataLookup(kind, candidate)
        try:
            native_key, native_metadata = providers.resolve_with_provider(
                candidate_lookup, answers=answers
            )
        except UnservedNamespace:
            continue
        except _SOURCE_FAILURES as error:
            raise _source_unavailable(f"looking up bridged {named}", error) from None
        if native_metadata is not None:
            bridge_cache.put(kind.value, identifier, candidate)
            return ResolvedRequestable(
                native_key, candidate, _overlay_bridge_media(native_metadata, bridge)
            )
    return ResolvedRequestable(None, None, None, bridge_summary=bridge)


@dataclass(frozen=True, slots=True)
class RequestOverrides:
    """Operator-only placement and add-time options for a new requested title."""

    root_folder: str | None = None
    profile: str | None = None
    minimum_availability: str | None = None
    numbering: str | None = None

    @property
    def any_set(self) -> bool:
        return any(
            value is not None
            for value in (
                self.root_folder,
                self.profile,
                self.minimum_availability,
                self.numbering,
            )
        )


class RequestRefused(Exception):
    """Nothing was changed. ``reason`` is for the log and may name what a
    requester must not learn; only ``code`` and ``left`` may be answered."""

    def __init__(self, code: RefusalCode, reason: str, *, left: int | None = None) -> None:
        super().__init__(code)
        self.code: RefusalCode = code
        self.reason = reason
        #: How many the limit still allows; only with ``limit_reached``.
        self.left = left


@dataclass(frozen=True, slots=True)
class Remaining:
    """What one person may still browse or ask for of one media type."""

    kind: str
    set_up: bool
    weekly_limit: int | None
    #: None: no limit.
    left: int | None
    can_request: bool = True


class _Searches(Protocol):
    def submit(self, target: LibraryTarget, item_keys: tuple[str, ...]) -> object: ...


@dataclass(frozen=True, slots=True)
class _Outcome:
    #: One row per part asked for, the ones held before included.
    rows: tuple[TitleRequest, ...]
    #: The title and the items of each newly requested part; None when nothing was new.
    added: tuple[LibraryTarget, Mapping[str | None, tuple[str, ...]]] | None = None
    #: The root folder of a title the request added; None for one already held.
    folder: str | None = None


class RequestService:
    def __init__(
        self,
        accounts: AccountService,
        store: RequestStore,
        defaults: RequestDefaultSettings,
        media_types: MediaTypeRegistry,
        discovery: DiscoveryService,
        held: HeldTitleFinder,
        details: LibraryDetailService,
        files: ItemFileService,
        writes: WriteCoordinator,
        searches: _Searches,
        availability: AvailabilityGate,
        live: Callable[[], Sequence[AcquisitionRecord]],
        being_removed: Callable[[], Collection[LibraryTarget]],
        *,
        answers: AnswerCache,
        enabled: Callable[[], bool] = lambda: True,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
        providers: MetadataProviderService | None = None,
        bridge_cache: BridgeIdentifierCache | None = None,
        background: Callable[[Callable[[], object]], object] | None = None,
    ) -> None:
        self._accounts = accounts
        self._store = store
        #: The admin's choice of folder and profile per media type.
        self.defaults = defaults
        self._media_types = media_types
        self._discovery = discovery
        self._held = held
        self._details = details
        self._files = files
        self._writes = writes
        self._searches = searches
        self._availability = availability
        self._live = live
        self._being_removed = being_removed
        #: Lookups for requesters, apart from what the library asked.
        self._answers = answers
        self._enabled = enabled
        self._clock = clock
        self._providers = providers
        self.bridge_cache = bridge_cache if bridge_cache is not None else BridgeIdentifierCache()
        self._background = background

    def request(
        self,
        token: str,
        kind: str,
        identifier: MetadataIdentifier,
        parts: Sequence[str] = (),
        *,
        overrides: RequestOverrides | None = None,
    ) -> tuple[TitleRequest, ...]:
        """Record what the session's account asks for, add and monitor it, and search.

        ``parts`` are ``ItemGroup`` keys, none for a title that is not divided.
        Parts the account already requested cost and change nothing. ``overrides``
        may only be supplied by non-requester operators. Raises :class:`RequestRefused`.
        """

        asked = tuple(dict.fromkeys(parts))
        effective_overrides = overrides or RequestOverrides()
        who = "an unknown session"
        try:
            principal = self._actor(token)
            assert principal.account is not None
            account = principal.account
            who = account.username
            if principal.allows("requests.own"):
                if not self._enabled():
                    raise RequestRefused("requests_off", "requests are switched off")
                if effective_overrides.any_set:
                    raise PermissionError("requesters may not override placement options")
            elif effective_overrides.any_set:
                effective_overrides = self._validate_overrides(kind, effective_overrides)
            title = self._resolve(
                account, kind, identifier, numbering=effective_overrides.numbering
            )
            # Decoded now, not under the write lock.
            self._held.warm()
            outcome = self._writes.run(
                lambda: self._record(token, identifier, title, asked, effective_overrides)
            )
        except RequestRefused as refusal:
            logger.info(
                "request by %s for %s %s:%r %s refused as %s: %s",
                who,
                kind,
                identifier.namespace,
                identifier.value,
                list(asked),
                refusal.code,
                refusal.reason,
            )
            raise
        if outcome.added is not None:
            target, items = outcome.added
            logger.info(
                "%s requested %s %r (%s)%s, %s/%s%s",
                who,
                kind,
                title.metadata.title,
                title.metadata.year,
                "".join(f", {part}" for part in items if part is not None),
                target.owner,
                target.key,
                "" if outcome.folder is None else f", added to {outcome.folder}",
            )
            if outcome.folder is not None and title.after_add is not None:
                self._run_after_add(target, title.after_add)
            self._search(target, items)
        return outcome.rows

    def remove(
        self,
        request_id: int,
        *,
        token: str | None,
        allow_any: bool = False,
    ) -> TitleRequest:
        """Soft-delete one active request without changing the library or weekly limit.

        Admins (``requests.view``, or API key with ``allow_any=True``) may remove
        any active request; requesters (``requests.own``) and editors
        (``library.manage``) may remove only their own. Raises :class:`LookupError`
        when no matching active row exists, and :class:`RequestRefused` when
        requests are off for a requester or the session lost access.
        """

        def _remove() -> tuple[TitleRequest, str]:
            if token is not None:
                principal = self._accounts.principal(token)
                if principal is None:
                    raise RequestRefused("kind_not_allowed", "the session may not remove requests")
                if principal.allows("requests.own") and not self._enabled():
                    raise RequestRefused("requests_off", "requests are switched off")
                if principal.allows("requests.view"):
                    user_id: int | None = None
                elif principal.account is not None and (
                    principal.allows("requests.own") or principal.allows("library.manage")
                ):
                    user_id = principal.account.id
                else:
                    raise RequestRefused("kind_not_allowed", "the session may not remove requests")
                actor = principal.account.username if principal.account is not None else "api-key"
            elif allow_any:
                user_id = None
                actor = "api-key"
            else:
                raise RequestRefused("kind_not_allowed", "the session may not remove requests")
            removed = self._store.cancel(request_id, cancelled_at=self._clock(), user_id=user_id)
            if removed is None:
                raise LookupError(f"no request {request_id}")
            return removed, actor

        removed, actor = self._writes.run(_remove)
        logger.info(
            "%s removed request %d for %s %r%s",
            actor,
            removed.id,
            removed.kind,
            removed.title,
            "" if removed.part_label is None else f" ({removed.part_label})",
        )
        return removed

    def remaining(self, user_id: int) -> tuple[Remaining, ...]:
        """What the account may browse or ask for: one entry per enabled media type."""

        account = self._accounts.get(user_id)
        permissions = ROLE_PERMISSIONS[account.role]
        if "discover.browse" in permissions:
            can_request = "requests.view" in permissions or "library.manage" in permissions
            return tuple(
                Remaining(
                    descriptor.metadata_kind.value,
                    self.defaults.get(descriptor.metadata_kind.value) is not None,
                    None,
                    None,
                    can_request=can_request,
                )
                for descriptor in self._media_types.descriptors
                if self._media_types.enabled(descriptor.owner)
            )
        return tuple(
            Remaining(
                allowance.kind,
                self.defaults.get(allowance.kind) is not None,
                allowance.weekly_limit,
                self._left(user_id, allowance),
                can_request=True,
            )
            for allowance in self._allowances(account)
            if allowance.allowed
        )

    # -- the rules -----------------------------------------------------------

    def _actor(self, token: str) -> Principal:
        principal = self._accounts.principal(token)
        if (
            principal is None
            or principal.account is None
            or not (
                principal.allows("requests.own")
                or principal.allows("library.manage")
                or principal.allows("requests.view")
            )
        ):
            raise RequestRefused("kind_not_allowed", "the session may not request")
        return principal

    def media_type(self, kind: str) -> MediaTypeDescriptor:
        """The descriptor of a media type that is on; else :class:`RequestRefused`."""

        try:
            descriptor = self._media_types.of_kind(kind)
        except LookupError:
            raise RequestRefused("kind_not_allowed", f"there is no media type {kind!r}") from None
        if not self._media_types.enabled(descriptor.owner):
            raise RequestRefused("kind_not_allowed", f"{kind} is switched off")
        return descriptor

    def _allowances(self, account: Account) -> tuple[RequestAllowance, ...]:
        permissions = ROLE_PERMISSIONS[account.role]
        if "requests.view" in permissions or "library.manage" in permissions:
            return tuple(
                RequestAllowance(descriptor.metadata_kind.value, True, None)
                for descriptor in self._media_types.descriptors
                if self._media_types.enabled(descriptor.owner)
            )
        return self._accounts.request_allowances(account) or ()

    def allowance(self, account: Account, kind: str) -> RequestAllowance | None:
        """The account's allowance of a media type it may request, or None."""

        for allowance in self._allowances(account):
            if allowance.kind == kind and allowance.allowed:
                return allowance
        return None

    def _left(self, user_id: int, allowance: RequestAllowance) -> int | None:
        if allowance.weekly_limit is None:
            return None
        counted = self._store.counted_since(user_id, allowance.kind, self._clock() - LIMIT_WINDOW)
        return max(0, allowance.weekly_limit - counted)

    def _validate_overrides(self, kind: str, overrides: RequestOverrides) -> RequestOverrides:
        """Validate placement and add-time overrides before any provider lookup."""

        descriptor = self.media_type(kind)
        if overrides.minimum_availability is not None:
            stages = descriptor.discovery.availability_adds or {}
            if not stages:
                raise ValueError(f"a {kind} has no minimum availability")
            if overrides.minimum_availability not in stages:
                raise ValueError(f"minimum availability must be one of: {', '.join(stages)}")
        if overrides.numbering is not None:
            choices = descriptor.discovery.numbering_prepares or {}
            if not choices:
                raise ValueError(f"a {kind} has no choice of numbering")
            if overrides.numbering not in choices:
                raise ValueError(f"numbering must be one of: {', '.join(choices)}")
        try:
            root_folder, profile = self.defaults.validate_override(
                kind, root_folder_key=overrides.root_folder, profile_key=overrides.profile
            )
        except LookupError as error:
            raise ValueError(str(error)) from None
        return RequestOverrides(
            root_folder=root_folder,
            profile=profile,
            minimum_availability=overrides.minimum_availability,
            numbering=overrides.numbering,
        )

    def _resolve(
        self,
        account: Account,
        kind: str,
        identifier: MetadataIdentifier,
        *,
        numbering: str | None = None,
    ) -> ResolvedTitle:
        """Ask the source, for a media type the account could get an answer about."""

        descriptor = self.media_type(kind)
        if self.allowance(account, kind) is None and not any(
            request.kind == kind for request in self._store.of_user(account.id)
        ):
            raise RequestRefused("kind_not_allowed", f"{kind} is not allowed to this account")
        try:
            resolved_id = identifier
            if self._providers is not None:
                resolved = resolve_requestable(
                    self._providers,
                    descriptor,
                    identifier,
                    answers=self._answers,
                    bridge_cache=self.bridge_cache,
                )
                if resolved is None:
                    raise RequestRefused(
                        "not_requestable",
                        f"no {kind} was found for {identifier.namespace}:{identifier.value}",
                    )
                if not resolved.requestable or resolved.native_identifier is None:
                    raise RequestRefused(
                        "not_requestable", "no native catalog entry exists for this identifier"
                    )
                resolved_id = resolved.native_identifier
            if numbering is None:
                return self._discovery.resolve(
                    kind, resolved_id, answers=self._answers, defer_prepare=True
                )
            return self._discovery.resolve(
                kind,
                resolved_id,
                answers=self._answers,
                numbering=numbering,
                defer_prepare=True,
            )
        except RequestRefused:
            raise
        except SourceUnavailable as error:
            raise RequestRefused("not_requestable", error.reason or str(error)) from None
        except MediaKindDisabled as error:
            raise RequestRefused("kind_not_allowed", str(error)) from error
        except SQLAlchemyError:
            raise
        except Exception as error:
            reason = f"{type(error).__name__}: {strip_urls(str(error))}"
            if not isinstance(error, _SOURCE_FAILURES):
                # A plugin runs in this process and can raise anything, so the
                # person reads the usual refusal; it may as well be a bug.
                logger.exception("resolving a requested %s title failed: %s", kind, reason)
            raise RequestRefused(
                "not_requestable", f"the source did not answer: {reason}"
            ) from error

    # -- the one write -------------------------------------------------------

    def _record(
        self,
        token: str,
        identifier: MetadataIdentifier,
        title: ResolvedTitle,
        asked: tuple[str, ...],
        overrides: RequestOverrides,
    ) -> _Outcome:
        # Read again: the source may have taken long enough for the admin to act.
        principal = self._actor(token)
        assert principal.account is not None
        account = principal.account
        is_requester = principal.allows("requests.own")
        if is_requester and not self._enabled():
            raise RequestRefused("requests_off", "requests are switched off")
        if is_requester and overrides.any_set:
            raise PermissionError("requesters may not override placement options")
        kind = title.kind
        self.media_type(kind)
        metadata = title.metadata
        own = [request for request in self._store.of_user(account.id) if request.kind == kind]
        previous: dict[str | None, TitleRequest] = {}
        # A removed title's request is history: it may be made again.
        for request in sharing_an_id(own, identifier, metadata.identifiers):
            if request.target is not None:
                previous.setdefault(request.part, request)
        wanted: tuple[str | None, ...] = asked or (None,)
        new = tuple(part for part in wanted if part not in previous)
        labels = self._labels(title.owner, metadata, new)
        if not new:
            return _Outcome(tuple(previous[part] for part in wanted))

        allowance = self.allowance(account, kind)
        if allowance is None:
            raise RequestRefused("kind_not_allowed", f"{kind} is not allowed to this account")
        defaults = self.defaults.get(kind)
        if is_requester:
            if defaults is None:
                raise RequestRefused(
                    "not_set_up", f"the defaults for requested {kind} titles are unset"
                )
            target, doubt = self.find_held(title.owner, metadata)
        else:
            target, doubt = self.find_held(title.owner, metadata)
            if target is None and defaults is None:
                raise RequestRefused(
                    "not_set_up", f"the defaults for requested {kind} titles are unset"
                )
        for request in previous.values():
            linked = request.target
            if doubt is None and linked is not None and linked != target:
                # Its source dropped the id the library knows it by.
                doubt = f"the account requested it before as {linked.owner}/{linked.key}"
        if target is not None:
            # Requested by ids this source does not share with the one then asked.
            previous.update((request.part, request) for request in own if request.target == target)
            new = tuple(part for part in new if part not in previous)
            if not new:
                return _Outcome(tuple(previous[part] for part in wanted))
            if doubt is None:
                doubt = self.module(title.owner, target.key).request_refusal(
                    target, metadata, tuple(part for part in new if part is not None)
                )
            if doubt is None and self._any_complete(target, new):
                raise RequestRefused(
                    "already_available",
                    f"{target.owner}/{target.key} has every file of {list(new)}",
                )
        left = self._left(account.id, allowance)
        if left is not None and len(new) > left:
            raise RequestRefused(
                "limit_reached",
                f"{len(new)} asked for with {left} of {allowance.weekly_limit} left",
                left=left,
            )
        if doubt is not None:
            name = "" if target is None else f"{target.owner}/{target.key}: "
            raise RequestRefused("not_requestable", name + doubt)

        folder = None
        if target is None:
            assert defaults is not None
            if overrides.any_set:
                overrides = self._validate_overrides(kind, overrides)
            # A variant's pair decides only where a new title goes.
            variant = self._requestable(title.owner).request_variant(metadata)
            base = self.defaults.get(kind, variant) or defaults
            placed = RequestDefaults(
                overrides.root_folder
                if overrides.root_folder is not None
                else base.root_folder_key,
                overrides.profile if overrides.profile is not None else base.profile_key,
            )
            folder = placed.root_folder_key
            target, items = self._add(
                title, placed, new, minimum_availability=overrides.minimum_availability
            )
        else:
            items = self._monitor(target, new)
        now = self._clock()
        identifiers = tuple(dict.fromkeys((identifier, *metadata.identifiers)))
        for request in self._store.record(
            [
                NewRequest(
                    account.id,
                    target,
                    kind,
                    identifiers,
                    metadata.title,
                    metadata.year,
                    part,
                    labels.get(part),
                    now,
                )
                for part in new
            ]
        ):
            previous[request.part] = request
        return _Outcome(tuple(previous[part] for part in wanted), (target, items), folder)

    def find_held(
        self, owner: str, metadata: MetadataResult
    ) -> tuple[LibraryTarget | None, str | None]:
        """The held title asked for, None for one not held, and why it cannot be
        told or touched now."""

        try:
            target = self._held.find(owner, metadata)
        except CannotTell as error:
            return None, str(error)
        if target is not None and target in self._being_removed():
            return target, "it is being removed"
        return target, None

    def _labels(
        self,
        owner: str,
        metadata: MetadataResult,
        parts: tuple[str | None, ...],
    ) -> Mapping[str | None, str]:
        """The label of each part, after refusing parts the title does not have."""

        groups = self._requestable(owner).request_parts(metadata)
        labels: dict[str | None, str] = {group.key: group.label for group in groups or ()}
        known = {None} if groups is None else set(labels)
        if unknown := [part for part in parts if part not in known]:
            raise RequestRefused(
                "not_requestable",
                "the title is divided and no part was named"
                if unknown == [None]
                else f"the title has no part {', '.join(map(str, unknown))}",
            )
        return labels

    def _any_complete(self, target: LibraryTarget, parts: tuple[str | None, ...]) -> bool:
        """Whether every item of one of these has a whole file."""

        module = self.module(target.owner, target.key)
        whole = whole_files(self._files.list(target))
        return any(
            items and whole.issuperset(items)
            for items in (module.requested_items(target, part) for part in parts)
        )

    def _add(
        self,
        title: ResolvedTitle,
        defaults: RequestDefaults,
        parts: tuple[str | None, ...],
        *,
        minimum_availability: str | None = None,
    ) -> tuple[LibraryTarget, Mapping[str | None, tuple[str, ...]]]:
        """Add the title, monitoring only what was asked for."""

        if minimum_availability is not None:
            stages = self._media_types.of_kind(title.kind).discovery.availability_adds or {}
            add = stages.get(minimum_availability)
            if add is None:
                raise ValueError(f"minimum availability must be one of: {', '.join(stages)}")
            title = replace(title, add=add)
        try:
            added = self._discovery.place(
                title,
                root_folder_key=defaults.root_folder_key,
                profile_key=defaults.profile_key,
                item_monitoring=False,
                only_free_folder=True,
            )
        except ValueError as error:
            # A folder that is taken, or metadata the library cannot hold.
            raise RequestRefused("not_requestable", str(error)) from error
        target = added.target
        if not added.created:
            raise RequestRefused(
                "not_requestable", f"{target.owner}/{target.key} is held under other ids"
            )
        items = self._items(target, parts)
        self._details.set_monitoring(
            target, items={key: True for keys in items.values() for key in keys}
        )
        if None not in parts:
            self._details.set_monitor_new_items(target, False)
        return target, items

    def _monitor(
        self, target: LibraryTarget, parts: tuple[str | None, ...]
    ) -> Mapping[str | None, tuple[str, ...]]:
        """Monitor what of a held title was asked for and has no whole file."""

        items = self._items(target, parts)
        whole = whole_files(self._files.list(target))
        missing = {key for keys in items.values() for key in keys if key not in whole}
        if not missing:
            return items
        details = self._details.get(target)
        if details is None or details.monitored:
            self._details.set_monitoring(target, items=dict.fromkeys(missing, True))
            return items
        # Switching the title on must start nothing but what was asked for.
        module = self._media_types.module_for(target.owner, target.key)
        self._details.set_monitoring(
            target,
            monitored=True,
            items={
                entry.item.key: entry.item.key in missing
                for entry in presented_items(module, target)
            },
        )
        self._details.set_monitor_new_items(target, False)
        return items

    def _requestable(self, owner: str) -> RequestableModule:
        """What of a title of the owner can be told from its metadata alone."""

        return requestable_module(self._media_types.get(owner).requestable, owner)

    def module(self, owner: str, key: str) -> RequestableModule:
        """The owner's module holding the one title under ``key``, or none."""

        return requestable_module(self._media_types.module_for(owner, key), owner)

    def _items(
        self, target: LibraryTarget, parts: tuple[str | None, ...]
    ) -> Mapping[str | None, tuple[str, ...]]:
        module = self.module(target.owner, target.key)
        items = {part: module.requested_items(target, part) for part in parts}
        if not all(items.values()):
            raise RequestRefused(
                "not_requestable", f"{target.owner}/{target.key} has no items for {list(parts)}"
            )
        return items

    def _run_after_add(
        self, target: LibraryTarget, after_add: Callable[[LibraryTarget], object]
    ) -> None:
        """Run deferred post-add enrichment in the background without blocking the request."""

        def work() -> None:
            try:
                after_add(target)
            except Exception:
                logger.exception(
                    "background enrichment for requested %s/%s failed", target.owner, target.key
                )

        if self._background is not None:
            self._background(work)
            return
        Thread(target=work, name="solarr-request-enrich", daemon=True).start()

    # -- the search ----------------------------------------------------------

    def _search(self, target: LibraryTarget, items: Mapping[str | None, tuple[str, ...]]) -> None:
        """Search for what is out, missing and not on its way, one search per part.

        A search takes one release, so one over several parts would get one of
        them. The request is recorded by now: a search that cannot start is
        left to the periodic search and the feeds.
        """

        try:
            module = self._media_types.module_for(target.owner, target.key)
            if (verdict := self._availability.held(module, target)) is not None:
                logger.info(
                    "%s/%s is not searched for yet: it waits to be %s",
                    target.owner,
                    target.key,
                    verdict.minimum,
                )
                return
            unwanted = unreleased_items(module, target, self._clock().astimezone(UTC).date())
            # An incomplete file is left to the automatic repair (ADR-0091).
            present = {item.item_key for item in self._files.list(target)}
            downloading = live_items(self._live())
        except Exception:  # noqa: BLE001 -- the request is recorded by now
            self._search_failed(target)
            return
        for keys in items.values():
            due = tuple(
                key
                for key in keys
                if key not in unwanted and key not in present and (target, key) not in downloading
            )
            if not due:
                continue
            try:
                self._searches.submit(target, due)
            except SearchBusyError as error:
                logger.info(
                    "%s/%s is already being searched for: %s", target.owner, target.key, error
                )
            except Exception:  # noqa: BLE001 -- the next part still gets its search
                self._search_failed(target)

    def _search_failed(self, target: LibraryTarget) -> None:
        logger.exception(
            "the search for requested %s/%s could not be started", target.owner, target.key
        )

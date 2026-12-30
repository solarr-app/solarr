"""Transport-independent quality-profile operations and policy resolution."""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass, replace
from functools import cache, partial
from typing import Protocol

from solarr.host import WriteCoordinator
from solarr.media import LibraryTarget, ReleaseReader, VideoReleaseReader
from solarr.policy.decision import DecisionPolicy
from solarr.policy.formats import CustomFormat
from solarr.quality.definitions import (
    DEFAULT_PROFILE,
    QualityCatalog,
    QualityProfile,
    QualityRegistry,
    usable_profiles,
)
from solarr.quality.languages import original_language
from solarr.quality.sizes import SizeLimit
from solarr.storage.formats import CustomFormatStore
from solarr.storage.metadata import TargetMetadataStore
from solarr.storage.quality import QualityProfileStore
from solarr.storage.quality_sizes import QualitySize, QualitySizeStore
from solarr_parser import Language

__all__ = [
    "CustomFormatService",
    "NameTaken",
    "QualityProfileService",
    "QualitySizeLimit",
    "QualitySizeService",
    "SizeChange",
    "SizeTable",
    "comparable_name",
    "name_slug",
]


class NameTaken(ValueError):
    """A format refused because another already has exactly its name."""

    def __init__(self, name: str) -> None:
        super().__init__(f"another custom format is already called {name!r}")
        self.name = name


def _no_kinds() -> Collection[str]:
    return ()


class CustomFormatService:
    """Transport-independent custom-format lifecycle.

    ``kinds`` answers the media kinds the host runs, the owners of its media
    modules. A format names the kinds it judges; a name only has to be
    distinct among formats judging a common
    kind, since no release is ever judged by both.
    """

    def __init__(
        self,
        store: CustomFormatStore,
        writes: WriteCoordinator,
        kinds: Callable[[], Collection[str]] = _no_kinds,
    ) -> None:
        self._store = store
        self._writes = writes
        self._kinds = kinds

    def known_media_kinds(self) -> tuple[str, ...]:
        """The media kinds a format can be scoped to, in a stable order."""

        return tuple(sorted(self._kinds()))

    def add(
        self, item: CustomFormat, *, distinct_name: bool = False, exact_name: bool = False
    ) -> CustomFormat:
        """Store a new format; with ``distinct_name``, refuse a name in use.

        Two formats sharing a name are two score rows nobody can tell apart,
        so the native surface asks for a distinct one. The check and the write
        are one critical section, so two concurrent creates of one name end
        with one format and one refusal rather than two of the same. The
        importers and the compatibility surface pass nothing: an import of both
        applications legitimately carries each one's copy of a guide format,
        and upstream refuses only an exact, case-sensitive repeat, which the
        compatibility surface asks for with ``exact_name`` and which
        raises :class:`NameTaken`. Either rule looks only at the formats
        judging a kind ``item`` judges.
        """

        def write() -> CustomFormat:
            self._refuse_unknown_kinds(item)
            stored = [other for other in self._store.list() if other.overlaps(item)]
            # A taken key is the store's conflict to report, and the truer one.
            if distinct_name and all(other.key != item.key for other in stored):
                _refuse_taken_name("custom format", item, stored)
            if exact_name and any(other.name == item.name for other in stored):
                raise NameTaken(item.name)
            return self._store.add(item)

        return self._writes.run(write)

    def replace(
        self, item: CustomFormat, *, distinct_name: bool = False, exact_name: bool = False
    ) -> CustomFormat:
        """Rewrite a format; with ``distinct_name``, refuse renaming onto another.

        Only a change of name, or of scope onto more media kinds, is checked: a
        format that already shares its name (an import can leave that) stays
        editable under it, so an edit is never refused over a clash it did not
        cause. ``exact_name`` is the
        compatibility surface's rule, as for :meth:`add`: another format with
        exactly this name raises :class:`NameTaken`, checked in the same
        critical section as the write.
        """

        def write() -> CustomFormat:
            self._refuse_unknown_kinds(item)
            held = self._store.get(item.key)
            # A wider scope can meet a format of the same name too.
            widened = not (item.media_kinds <= held.media_kinds)
            renamed = widened or comparable_name(held.name) != comparable_name(item.name)
            stored = [other for other in self._store.list() if other.overlaps(item)]
            if distinct_name and renamed:
                _refuse_taken_name("custom format", item, stored)
            if exact_name and any(
                other.key != item.key and other.name == item.name for other in stored
            ):
                raise NameTaken(item.name)
            return self._store.replace(item)

        return self._writes.run(write)

    def fork(
        self,
        key: str,
        kinds: frozenset[str],
        item: CustomFormat,
        *,
        addressed_on: str | None = None,
    ) -> CustomFormat:
        """Give ``kinds`` their own copy of format ``key``: ``item``, under a new key.

        The original goes on judging its other kinds unchanged; the copy judges
        ``kinds`` alone, from every profile's score of the original. This is how
        a write meant for some kinds' releases leaves the others' alone, as two
        separate applications each held their own format.
        ``addressed_on`` is the compat surface whose id moves to the copy, if
        any. A name must be distinct among the formats judging ``kinds``, and
        exactly so (upstream's rule), which the original no longer is.
        """

        def write() -> CustomFormat:
            original = self._store.get(key)
            judged = original.media_kinds
            remaining = judged - kinds
            if not kinds or not kinds <= judged or not remaining:
                raise ValueError(
                    f"custom format {key!r} judges no kind beyond {sorted(kinds)!r} to fork from"
                )
            copy = replace(item, media_kinds=kinds)
            self._refuse_unknown_kinds(copy)
            if any(
                other.key != key and other.name == copy.name and other.overlaps(copy)
                for other in self._store.list()
            ):
                raise NameTaken(copy.name)
            return self._store.fork(key, remaining, copy, addressed_on)

        return self._writes.run(write)

    def narrow(self, key: str, kind: str, *, addressed_on: str) -> None:
        """Stop format ``key`` judging ``kind``; removed once it judges nothing.

        The id ``addressed_on`` knew it by is retired, as a delete there
        answers; the other kinds keep the format and its scores.
        """

        def write() -> None:
            original = self._store.get(key)
            remaining = original.media_kinds - {kind}
            if remaining:
                self._store.narrow(key, remaining, addressed_on)
            else:
                self._store.remove(key)

        self._writes.run(write)

    def remove(self, key: str) -> None:
        self._writes.run(lambda: self._store.remove(key))

    def atomically[ResultT](self, operation: Callable[[], ResultT]) -> ResultT:
        """Run a read, a decision and the writes it makes as one host write.

        For a caller deciding which of this service's writes to make from what
        it reads first, as the compat surface decides between rewriting,
        forking and narrowing a format: no other write lands in between, so the
        decision still holds when it is carried out. The writes it
        makes join this one transaction.
        """

        return self._writes.run(operation)

    def _refuse_unknown_kinds(self, item: CustomFormat) -> None:
        known = frozenset(self._kinds())
        unknown = sorted(item.media_kinds - known) if known else []
        if unknown:
            raise ValueError(f"unknown media kind: {unknown[0]!r}")

    def get(self, key: str) -> CustomFormat:
        return self._store.get(key)

    def list(self) -> tuple[CustomFormat, ...]:
        return self._store.list()


@dataclass(frozen=True, slots=True)
class SizeTable:
    """Where one media kind's size limits live in the stored table (ADR-0048 Decision 3).

    ``qualities`` maps each native definition the kind's table can hold to the
    upstream quality id its row is stored under, in the table's own order;
    ``defaults`` is the captured upstream value for a row never written.
    """

    surface: str
    qualities: Mapping[str, int]
    defaults: Mapping[int, QualitySize]


@dataclass(frozen=True, slots=True)
class SizeChange:
    """One requested limit for one media kind's quality.

    ``preferred_stated`` says whether ``limit.preferred`` is what the writer
    asked for (``None`` then means "prefer the largest"); when it is false the
    row keeps the preference it has, clamped into the new range.
    """

    kind: str
    definition: str
    limit: SizeLimit
    preferred_stated: bool = False


@dataclass(frozen=True, slots=True)
class QualitySizeLimit:
    """One media kind's effective limit for one native quality definition."""

    kind: str
    definition: str
    limit: SizeLimit
    configured: bool
    #: The captured upstream default, what a reset of this row answers again.
    default: SizeLimit


class QualitySizeService:
    """Per-surface quality size limits, written under the coordinator.

    One stored table serves both the compatibility surfaces, by upstream quality
    id, and the native policy, by media kind and native definition (ADR-0048
    Decision 3). The effective limit is the stored row or, for a row never
    written, the captured upstream default — the same answer a compat read
    gives, so what a client is told is what the decision path enforces.
    """

    def __init__(
        self,
        store: QualitySizeStore,
        writes: WriteCoordinator,
        tables: Mapping[str, SizeTable] | None = None,
    ) -> None:
        self._store = store
        self._writes = writes
        self._tables: Mapping[str, SizeTable] = tables or {}

    def list(self, surface: str) -> tuple[QualitySize, ...]:
        return self._store.list(surface)

    def replace(self, sizes: Sequence[QualitySize]) -> tuple[QualitySize, ...]:
        return self._writes.run(lambda: self._store.replace(sizes))

    @property
    def kinds(self) -> tuple[str, ...]:
        return tuple(self._tables)

    def limits(self, kind: str) -> tuple[QualitySizeLimit, ...]:
        """Every native definition's effective limit for one media kind."""

        table = self._table(kind)
        stored = {size.quality_id: size for size in self._store.list(table.surface)}
        found: list[QualitySizeLimit] = []
        for definition, quality_id in table.qualities.items():
            captured = table.defaults.get(quality_id)
            default = (
                SizeLimit()
                if captured is None
                else SizeLimit(captured.minimum, captured.maximum, captured.preferred)
            )
            size = stored.get(quality_id)
            limit = (
                default if size is None else SizeLimit(size.minimum, size.maximum, size.preferred)
            )
            found.append(QualitySizeLimit(kind, definition, limit, size is not None, default))
        return tuple(found)

    def policy(self, kind: str) -> Mapping[str, SizeLimit]:
        """Native definition id to effective limit, for the decision path.

        A kind with no table has no limits: nothing constrains it.
        """

        if kind not in self._tables:
            return {}
        return {entry.definition: entry.limit for entry in self.limits(kind)}

    def configure(self, changes: Sequence[SizeChange]) -> None:
        """Store limit changes; a change that states no preference keeps the row's.

        Every change is resolved and validated before any is written, so a
        refused request stores nothing. A stated preference must lie within
        the new range (``ValueError``); an unstated one keeps the stored or
        default ``preferred`` size, clamped into the new range when the range
        moved past it, so an edit of the range alone leaves what a compat read
        answers for it as close as it can.
        """

        pending: list[tuple[SizeTable, int, SizeLimit, bool]] = []
        for change in changes:
            table = self._table(change.kind)
            quality_id = table.qualities.get(change.definition)
            if quality_id is None:
                raise LookupError(
                    f"{change.kind} size limits have no quality {change.definition!r}"
                )
            preferred = change.limit.preferred
            if change.preferred_stated and preferred is not None:
                if preferred < change.limit.minimum:
                    raise ValueError(
                        f"size preference {preferred} must not be below the minimum "
                        f"{change.limit.minimum}"
                    )
                if change.limit.maximum and preferred > change.limit.maximum:
                    raise ValueError(
                        f"size preference {preferred} must not be above the maximum "
                        f"{change.limit.maximum}"
                    )
            pending.append((table, quality_id, change.limit, change.preferred_stated))
        self._writes.run(lambda: self._configure(pending))

    def reset(self, kind: str, definition: str) -> None:
        """Forget one quality's stored limits, back to the captured upstream default.

        The compat read of the same row answers that default again too, since
        both read the one table (ADR-0048 Decision 3).
        """

        table = self._table(kind)
        quality_id = table.qualities.get(definition)
        if quality_id is None:
            raise LookupError(f"{kind} size limits have no quality {definition!r}")
        self._writes.run(lambda: self._store.forget([(table.surface, quality_id)]))

    def reset_all(self) -> None:
        """Forget every kind's stored limits at once, back to the captured defaults.

        Only rows a native definition maps to are forgotten: a compat-only row
        (a surface quality with no native definition) is not listed natively,
        so a native reset leaves it alone. One transaction, so the table is
        never left half reset.
        """

        rows = [
            (table.surface, quality_id)
            for table in self._tables.values()
            for quality_id in table.qualities.values()
        ]
        self._writes.run(lambda: self._store.forget(rows))

    def _configure(self, pending: Sequence[tuple[SizeTable, int, SizeLimit, bool]]) -> None:
        stored: dict[str, dict[int, QualitySize]] = {}
        sizes: list[QualitySize] = []
        for table, quality_id, limit, stated in pending:
            rows = stored.get(table.surface)
            if rows is None:
                rows = {size.quality_id: size for size in self._store.list(table.surface)}
                stored[table.surface] = rows
            current = rows.get(quality_id) or table.defaults.get(quality_id)
            if stated:
                preferred = limit.preferred
            else:
                preferred = None if current is None else current.preferred
                if preferred is not None:
                    preferred = max(preferred, limit.minimum)
                    if limit.maximum:
                        preferred = min(preferred, limit.maximum)
            sizes.append(
                QualitySize(table.surface, quality_id, limit.minimum, limit.maximum, preferred)
            )
        self._store.replace(sizes)

    def _table(self, kind: str) -> SizeTable:
        table = self._tables.get(kind)
        if table is None:
            raise LookupError(f"no size limits for media kind {kind!r}")
        return table


class QualityProfileService:
    def __init__(
        self,
        registry: QualityRegistry,
        store: QualityProfileStore,
        writes: WriteCoordinator,
        formats: CustomFormatService | None = None,
        metadata: TargetMetadataStore | None = None,
        *,
        catalog: QualityCatalog | None = None,
        reader_for: Callable[[str], ReleaseReader] | None = None,
    ) -> None:
        """``metadata`` states each target's original language; without it no
        target's is known."""

        self._registry = registry
        self._catalog = catalog
        self._store = store
        self._writes = writes
        self._formats = formats
        self._metadata = metadata
        default_reader = VideoReleaseReader(registry)
        self._reader_for: Callable[[str], ReleaseReader] = (
            (lambda _owner: default_reader) if reader_for is None else reader_for
        )

    def _domain_for(self, owner: str) -> str:
        return self._reader_for(owner).domain

    @property
    def registry(self) -> QualityRegistry:
        return self._registry

    @property
    def domains(self) -> tuple[str, ...]:
        """Quality domains registered with this service, in catalog order."""

        if self._catalog is not None:
            return self._catalog.domains
        return (self._registry.domain,)

    def registry_for(self, domain: str) -> QualityRegistry:
        """The quality registry for ``domain``."""

        if self._catalog is not None:
            return self._catalog.registry(domain)
        if domain == self._registry.domain:
            return self._registry
        raise LookupError(f"unknown quality domain: {domain!r}")

    def _default_profile(self, domain: str) -> QualityProfile:
        if self._catalog is not None:
            return self._catalog.default_profile(domain)
        if domain == DEFAULT_PROFILE.domain:
            return DEFAULT_PROFILE
        raise LookupError(f"unknown quality domain: {domain!r}")

    def validate_domain(self, target: LibraryTarget, profile: QualityProfile) -> None:
        """Refuse assigning ``profile`` to ``target`` when their quality domains differ."""

        expected = self._domain_for(target.owner)
        if profile.domain != expected:
            usable = [held.key for held in self._store.list() if held.domain == expected]
            raise ValueError(
                f"quality profile {profile.key!r} belongs to domain {profile.domain!r}, "
                f"not {expected!r}; {usable_profiles(expected, usable)}"
            )

    def add(self, profile: QualityProfile, *, distinct_name: bool = False) -> QualityProfile:
        """Store a new profile; ``distinct_name`` as :meth:`CustomFormatService.add`.

        A domain's default key is refused for another domain: it would keep that
        default from being redefined.
        """

        self.registry_for(profile.domain).validate(profile.definition_ids)
        if any(
            domain != profile.domain and self._default_profile(domain).key == profile.key
            for domain in self.domains
        ):
            raise ValueError(f"quality profile key {profile.key!r} is reserved")

        def write() -> QualityProfile:
            stored = self._store.list()
            if distinct_name and all(other.key != profile.key for other in stored):
                _refuse_taken_name("quality profile", profile, stored)
            return self._store.add(profile)

        return self._writes.run(write)

    def store_default(self, domain: str) -> QualityProfile | None:
        """Store ``domain``'s built-in default where the domain has no profile.

        A title is added with a stored profile, and a stored one can be edited.
        ``None`` where the domain already has one.
        """

        def write() -> QualityProfile | None:
            if any(held.domain == domain for held in self._store.list()):
                return None
            return self.add(self._default_profile(domain))

        return self._writes.run(write)

    def replace(self, profile: QualityProfile, *, distinct_name: bool = False) -> QualityProfile:
        """Rewrite a profile; ``distinct_name`` as :meth:`CustomFormatService.replace`."""

        self.registry_for(profile.domain).validate(profile.definition_ids)

        def write() -> QualityProfile:
            held = self._store.get(profile.key)
            if held.domain != profile.domain:
                raise ValueError(
                    f"quality profile {profile.key!r} belongs to domain {held.domain!r}, "
                    f"not {profile.domain!r}"
                )
            if distinct_name and comparable_name(held.name) != comparable_name(profile.name):
                _refuse_taken_name("quality profile", profile, self._store.list())
            return self._store.replace(profile)

        return self._writes.run(write)

    def remove(self, key: str) -> None:
        self._writes.run(lambda: self._store.remove(key))

    def get(self, key: str) -> QualityProfile:
        return self._store.get(key)

    def list(self) -> tuple[QualityProfile, ...]:
        return self._store.list()

    def assign(self, target: LibraryTarget, profile_key: str) -> None:
        expected_domain = self._domain_for(target.owner)
        self._writes.run(
            lambda: self._store.assign(target, profile_key, expected_domain=expected_domain)
        )

    def unassign(self, target: LibraryTarget) -> None:
        self._writes.run(lambda: self._store.unassign(target))

    def assignment(self, target: LibraryTarget) -> str | None:
        return self._store.assignment(target)

    def effective(self, target: LibraryTarget) -> QualityProfile:
        """The profile a target selects releases with.

        An unassigned target uses the stored profile under its domain's default
        key when one exists in that domain, so a deployment can redefine the
        default without touching every target, and the domain's built-in
        default otherwise.
        """

        assigned = self._store.assignment(target)
        if assigned is not None:
            return self._store.get(assigned)
        return self._effective_default(target.owner)

    def _effective_default(
        self,
        owner: str,
        stored_profiles: Mapping[str, QualityProfile] | None = None,
    ) -> QualityProfile:
        domain = self._domain_for(owner)
        default_profile = self._default_profile(domain)
        if stored_profiles is not None:
            stored = stored_profiles.get(default_profile.key)
        else:
            try:
                stored = self._store.get(default_profile.key)
            except LookupError:
                return default_profile
        return stored if stored is not None and stored.domain == domain else default_profile

    def policy(self, target: LibraryTarget) -> DecisionPolicy:
        """The decision policy for one target, over the formats defined now.

        Formats are read per policy rather than cached: an edited format has to
        change the next decision, not the next restart.
        """

        formats = self._formats.list() if self._formats is not None else ()
        judged = tuple(item for item in formats if item.applies_to(target.owner))
        domain = self._domain_for(target.owner)
        return DecisionPolicy(
            self.registry_for(domain),
            self.effective(target),
            judged,
            cache(partial(self.original_language, target)),
            reader=self._reader_for(target.owner),
        )

    def original_language(self, target: LibraryTarget) -> Language | None:
        """A target's original language, as its recorded metadata states it."""

        if self._metadata is None:
            return None
        return original_language(self._metadata.original_language(target))

    def policies(self, targets: Sequence[LibraryTarget]) -> Mapping[LibraryTarget, DecisionPolicy]:
        """Effective policies for a collection, with configuration read once.

        Library projections can contain thousands of targets. Resolving each
        through :meth:`policy` would reread assignments, profiles and formats
        per row, so this is the collection form of the same policy contract.
        """

        profiles = self.effective_profiles(targets)
        formats = self._formats.list() if self._formats is not None else ()
        # Only the formats judging a target's kind decide for it.
        by_kind: dict[str, tuple[CustomFormat, ...]] = {}
        readers: dict[str, ReleaseReader] = {}
        registries: dict[str, QualityRegistry] = {}
        for target in profiles:
            if target.owner not in by_kind:
                by_kind[target.owner] = tuple(
                    item for item in formats if item.applies_to(target.owner)
                )
                readers[target.owner] = self._reader_for(target.owner)
                registries[target.owner] = self.registry_for(self._domain_for(target.owner))
        # Read once, and only if some judged name states no language.
        summaries = cache(lambda: {} if self._metadata is None else self._metadata.summaries())

        def language(target: LibraryTarget) -> Language | None:
            found = summaries().get(target)
            return None if found is None else original_language(found.original_language)

        return {
            target: DecisionPolicy(
                registries[target.owner],
                profile,
                by_kind[target.owner],
                partial(language, target),
                reader=readers[target.owner],
            )
            for target, profile in profiles.items()
        }

    def effective_profiles(
        self, targets: Sequence[LibraryTarget]
    ) -> Mapping[LibraryTarget, QualityProfile]:
        """:meth:`effective` for a collection, with assignments and profiles read once.

        Only these targets' assignments are read, so one title's policy does not
        cost a read of the whole library's.
        """

        assignments = self._store.assignments(targets)
        profiles = {profile.key: profile for profile in self._store.list()}
        effective: dict[LibraryTarget, QualityProfile] = {}
        for target in targets:
            assigned = assignments.get(target)
            if assigned is not None:
                profile = profiles.get(assigned)
                if profile is None:
                    raise LookupError(f"unknown quality profile: {assigned!r}")
                effective[target] = profile
                continue
            effective[target] = self._effective_default(target.owner, profiles)
        return effective


class _Named(Protocol):
    @property
    def key(self) -> str: ...
    @property
    def name(self) -> str: ...


def _refuse_taken_name(noun: str, item: _Named, stored: Sequence[_Named]) -> None:
    wanted = comparable_name(item.name)
    if any(other.key != item.key and comparable_name(other.name) == wanted for other in stored):
        raise ValueError(f"another {noun} is already called {item.name.strip()!r}")


def comparable_name(name: str) -> str:
    """A name as a reader tells it apart: case, padding and composition aside."""

    return unicodedata.normalize("NFKC", name).strip().casefold()


_NOT_SLUG = re.compile(r"[^a-z0-9]+")


def name_slug(name: str, fallback: str) -> str:
    """The key-shaped form of a setting's name: ASCII, lower case, hyphenated.

    Accents are transliterated rather than dropped, so ``Série`` reads as
    ``serie`` instead of ``s-rie``. Only a newly derived key goes through this;
    a stored key is never re-derived, so a key minted before this rule stays.
    A letter with no decomposition (``ø``, ``æ``, ``ł``) is still a
    separator; the key is internal, so that costs readability, not identity.
    A name with nothing transliterable left is the ``fallback``.
    """

    decomposed = unicodedata.normalize("NFKD", name.strip().casefold())
    plain = "".join(character for character in decomposed if not unicodedata.combining(character))
    return _NOT_SLUG.sub("-", plain).strip("-") or fallback

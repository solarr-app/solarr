"""Media-agnostic coordination of opaque release readings and target-local claims."""

from __future__ import annotations

from collections.abc import Callable
from typing import Protocol, runtime_checkable

from solarr_plugin_api import Release

from .claims import (
    LibraryTarget,
    MediaClaim,
    MediaItem,
    MediaTypeModule,
    TargetEvaluation,
    TargetProvenance,
)
from .reader import OfferReader, ReleaseReader, ReleaseReading, TitleInheritingReader

NeutralReader = Callable[[ReleaseReader, str], tuple[ReleaseReading, ...]]
ContextReader = Callable[[ReleaseReader, str, object], tuple[ReleaseReading, ...]]


@runtime_checkable
class _CategorizedModule(Protocol):
    @property
    def feed_categories(self) -> tuple[int, ...]: ...


def _category_matches(category: int, spec: int) -> bool:
    """Whether a release's Newznab ``category`` belongs to a module's ``spec``.

    Thousand-family bases (e.g. ``2000``, ``5000``) cover every sub-category in
    that thousand (``2040``, ``5070``); specific sub-categories (e.g. ``3030``)
    match only themselves.
    """

    if spec > 0 and spec % 1000 == 0:
        return (category // 1000) * 1000 == spec
    return category == spec


def _no_fallback(_reader: ReleaseReader, _release_value: str) -> tuple[ReleaseReading, ...]:
    return ()


def _with_grabbed(
    reader: ReleaseReader,
    readings: tuple[ReleaseReading, ...],
    grabbed: ReleaseReading | None,
) -> tuple[ReleaseReading, ...]:
    if grabbed is None or not isinstance(reader, TitleInheritingReader):
        return readings
    return reader.inherit_title(readings, grabbed)


def _with_offer(
    reader: ReleaseReader, readings: tuple[ReleaseReading, ...], offered: Release | None
) -> tuple[ReleaseReading, ...]:
    if offered is None or not isinstance(reader, OfferReader):
        return readings
    return reader.with_offer(readings, offered)


class ClaimCoordinator:
    """Route opaque targets to their owners and preserve every valid claim."""

    def __init__(self, modules: tuple[MediaTypeModule, ...]) -> None:
        registry: dict[str, MediaTypeModule] = {}
        domain_categories: dict[str, set[int]] = {}
        for module in modules:
            owner = module.owner
            if not owner.strip():
                raise ValueError("module owner must be non-blank")
            if owner in registry:
                raise ValueError(f"duplicate module owner: {owner!r}")
            registry[owner] = module
            if isinstance(module, _CategorizedModule):
                domain_categories.setdefault(module.reader.domain, set()).update(
                    module.feed_categories
                )
        self._modules = modules
        self._registry = registry
        self._domain_categories: dict[str, frozenset[int]] = {
            domain: frozenset(categories) for domain, categories in domain_categories.items()
        }

    def resolve(
        self,
        release_value: str,
        *,
        scope: tuple[LibraryTarget, ...] = (),
        categories: tuple[int, ...] = (),
        offered: Release | None = None,
    ) -> frozenset[MediaClaim]:
        """The claims a release name reads as.

        ``offered`` is the release as the indexer returned it, for a reader
        that uses what is stated beside the name.
        """

        return self._resolve(
            release_value,
            scope,
            lambda reader, value: _with_offer(reader, reader.parse_candidates(value), offered),
            lambda reader, value, context: _with_offer(
                reader, reader.parse_with_context(value, context), offered
            ),
            lambda reader, value: reader.fallback_candidates(value),
            allowed_domains=frozenset() if scope else self._matched_domains(categories),
        )

    def resolve_path(
        self,
        path: str,
        *,
        scope: tuple[LibraryTarget, ...] = (),
        grabbed: ReleaseReading | None = None,
    ) -> frozenset[MediaClaim]:
        """The claims a file's path reads as.

        ``grabbed`` is the reading of the release the file came with. A name
        that states no title is read under that release's, which may number
        its seasons its own way.
        """

        return self._resolve(
            path,
            scope,
            lambda reader, value: _with_grabbed(
                reader, reader.parse_path_candidates(value), grabbed
            ),
            lambda reader, value, context: _with_grabbed(
                reader, reader.parse_path_with_context(value, context), grabbed
            ),
            _no_fallback,
        )

    def _matched_domains(self, categories: tuple[int, ...]) -> frozenset[str]:
        """Domains whose derived ``feed_categories`` match at least one category.

        Unknown or custom categories co-occurring with a known domain category
        are ignored. Returns an empty set only when no category matches any
        known domain, in which case every registered module is evaluated.
        """

        if not categories:
            return frozenset()
        return frozenset(
            domain
            for domain, specs in self._domain_categories.items()
            if any(_category_matches(category, spec) for category in categories for spec in specs)
        )

    def _resolve(
        self,
        release_value: str,
        scope: tuple[LibraryTarget, ...],
        neutral_reader: NeutralReader,
        context_reader: ContextReader,
        fallback_reader: NeutralReader,
        *,
        allowed_domains: frozenset[str] = frozenset(),
    ) -> frozenset[MediaClaim]:
        """``fallback_reader`` reads what no candidate reading covers, and only
        then: a release name nothing parses may still name a whole season by
        that season's own title, as upstream's download decisions fall back
        to ``ParseSeasonTitle``. A path never does, so its fallback reads
        nothing. Neutral and fallback readings are cached once per reader
        domain so modules sharing a domain (e.g. movie and tv) parse once."""

        by_domain: dict[str, tuple[tuple[ReleaseReading, ...], tuple[ReleaseReading, ...]]] = {}

        def domain_readings(
            reader: ReleaseReader,
        ) -> tuple[tuple[ReleaseReading, ...], tuple[ReleaseReading, ...]]:
            domain = reader.domain
            cached = by_domain.get(domain)
            if cached is None:
                neutral = neutral_reader(reader, release_value)
                fallback = () if neutral else fallback_reader(reader, release_value)
                cached = (neutral or fallback, fallback)
                by_domain[domain] = cached
            return cached

        evaluations = self._evaluations(release_value, domain_readings, scope, allowed_domains)
        accepted: set[MediaClaim] = set()

        for evaluation in evaluations:
            module = self._registry[evaluation.target.owner]
            reader = module.reader
            _, fallback = domain_readings(reader)
            context = module.parser_context(evaluation.target)
            interpretations = context_reader(reader, release_value, context) + fallback
            expansion = module.expand(evaluation.target)
            proposed = module.claims(evaluation, interpretations)
            self._validate_claims(evaluation, interpretations, expansion, proposed)
            accepted.update(proposed)

        return frozenset(accepted)

    def _evaluations(
        self,
        release_value: str,
        domain_readings: Callable[
            [ReleaseReader], tuple[tuple[ReleaseReading, ...], tuple[ReleaseReading, ...]]
        ],
        scope: tuple[LibraryTarget, ...],
        allowed_domains: frozenset[str] = frozenset(),
    ) -> tuple[TargetEvaluation, ...]:
        if scope:
            unique_targets = tuple(dict.fromkeys(scope))
            for target in unique_targets:
                if target.owner not in self._registry:
                    raise LookupError(f"unregistered target owner: {target.owner!r}")
            return tuple(
                TargetEvaluation(target, TargetProvenance.SCOPED) for target in unique_targets
            )

        eligible = [
            module
            for module in self._modules
            if not allowed_domains or module.reader.domain in allowed_domains
        ]
        evaluations: list[TargetEvaluation] = []
        for module in eligible:
            neutral = domain_readings(module.reader)[0]
            proposed = module.possible_targets(release_value, neutral)
            if len(set(proposed)) != len(proposed):
                raise ValueError(f"module {module.owner!r} proposed duplicate targets")
            for target in proposed:
                if target.owner != module.owner:
                    raise ValueError(f"module {module.owner!r} proposed a foreign target")
                evaluations.append(TargetEvaluation(target, TargetProvenance.DISCOVERED))
        return tuple(evaluations)

    @staticmethod
    def _validate_claims(
        evaluation: TargetEvaluation,
        interpretations: tuple[ReleaseReading, ...],
        expansion: tuple[MediaItem, ...],
        claims: frozenset[MediaClaim],
    ) -> None:
        expansion_set = set(expansion)
        interpretation_set = set(interpretations)
        claimed_readings: set[ReleaseReading] = set()

        for claim in claims:
            if claim.target != evaluation.target:
                raise ValueError("module returned a claim for another target")
            if claim.reading not in interpretation_set:
                raise ValueError("claim interpretation is outside the target-local parser view")
            if claim.reading in claimed_readings:
                raise ValueError(
                    "one target evaluation produced multiple claims for one interpretation"
                )
            claimed_readings.add(claim.reading)
            if not claim.items:
                raise ValueError("claim items must be non-empty")
            if len(set(claim.items)) != len(claim.items):
                raise ValueError("claim items must be distinct")
            if any(item.target != evaluation.target for item in claim.items):
                raise ValueError("claim item belongs to another target")
            if any(item not in expansion_set for item in claim.items):
                raise ValueError("claim item is outside the target expansion")

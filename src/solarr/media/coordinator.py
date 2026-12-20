"""Media-agnostic coordination of parser evidence and target-local claims."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace

from solarr_parser import (
    ParsedRelease,
    TitleContext,
    parse_candidates,
    parse_path_candidates,
    parse_season_title,
)

from .claims import (
    LibraryTarget,
    MediaClaim,
    MediaItem,
    MediaTypeModule,
    TargetEvaluation,
    TargetProvenance,
)

Parser = Callable[[str], tuple[ParsedRelease, ...]]
ContextParser = Callable[[str, TitleContext], tuple[ParsedRelease, ...]]


def _season_title(release_value: str) -> tuple[ParsedRelease, ...]:
    release = parse_season_title(release_value)
    return () if release is None else (release,)


def _no_fallback(_release_value: str) -> tuple[ParsedRelease, ...]:
    return ()


class ClaimCoordinator:
    """Route opaque targets to their owners and preserve every valid claim."""

    def __init__(self, modules: tuple[MediaTypeModule, ...]) -> None:
        registry: dict[str, MediaTypeModule] = {}
        for module in modules:
            owner = module.owner
            if not owner.strip():
                raise ValueError("module owner must be non-blank")
            if owner in registry:
                raise ValueError(f"duplicate module owner: {owner!r}")
            registry[owner] = module
        self._modules = modules
        self._registry = registry

    def resolve(
        self,
        release_value: str,
        *,
        scope: tuple[LibraryTarget, ...] = (),
    ) -> frozenset[MediaClaim]:
        return self._resolve(
            release_value,
            scope,
            lambda value: parse_candidates(value),
            lambda value, context: parse_candidates(value, context=context),
            _season_title,
        )

    def resolve_path(
        self,
        path: str,
        *,
        scope: tuple[LibraryTarget, ...] = (),
        grabbed: ParsedRelease | None = None,
    ) -> frozenset[MediaClaim]:
        """The claims a file's path reads as.

        ``grabbed`` is the reading of the release the file came with. A name
        that states no title is read under that release's, which may number
        its seasons its own way.
        """

        def titled(readings: tuple[ParsedRelease, ...]) -> tuple[ParsedRelease, ...]:
            if grabbed is None:
                return readings
            return tuple(
                reading
                if reading.title or reading.all_titles
                else replace(reading, title=grabbed.title, all_titles=grabbed.all_titles)
                for reading in readings
            )

        return self._resolve(
            path,
            scope,
            lambda value: titled(parse_path_candidates(value)),
            lambda value, context: titled(parse_path_candidates(value, context=context)),
            _no_fallback,
        )

    def _resolve(
        self,
        release_value: str,
        scope: tuple[LibraryTarget, ...],
        neutral_parser: Parser,
        context_parser: ContextParser,
        fallback_parser: Parser,
    ) -> frozenset[MediaClaim]:
        """``fallback_parser`` reads what no candidate reading covers, and only
        then: a release name nothing parses may still name a whole season by
        that season's own title, as upstream's download decisions fall back
        to ``ParseSeasonTitle``. A path never does, so its fallback reads
        nothing. The fallback reading joins every target's view beside the
        target's own readings; which season it is, if any, is the module's
        to decide from its titles."""

        neutral = neutral_parser(release_value)
        fallback = () if neutral else fallback_parser(release_value)
        neutral = neutral or fallback
        evaluations = self._evaluations(release_value, neutral, scope)
        accepted: set[MediaClaim] = set()

        for evaluation in evaluations:
            module = self._registry[evaluation.target.owner]
            context = module.parser_context(evaluation.target)
            interpretations = context_parser(release_value, context) + fallback
            expansion = module.expand(evaluation.target)
            proposed = module.claims(evaluation, interpretations)
            self._validate_claims(evaluation, interpretations, expansion, proposed)
            accepted.update(proposed)

        return frozenset(accepted)

    def _evaluations(
        self,
        release_value: str,
        neutral: tuple[ParsedRelease, ...],
        scope: tuple[LibraryTarget, ...],
    ) -> tuple[TargetEvaluation, ...]:
        if scope:
            unique_targets = tuple(dict.fromkeys(scope))
            for target in unique_targets:
                if target.owner not in self._registry:
                    raise LookupError(f"unregistered target owner: {target.owner!r}")
            return tuple(
                TargetEvaluation(target, TargetProvenance.SCOPED) for target in unique_targets
            )

        evaluations: list[TargetEvaluation] = []
        for module in self._modules:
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
        interpretations: tuple[ParsedRelease, ...],
        expansion: tuple[MediaItem, ...],
        claims: frozenset[MediaClaim],
    ) -> None:
        expansion_set = set(expansion)
        interpretation_set = set(interpretations)
        claimed_interpretations: set[ParsedRelease] = set()

        for claim in claims:
            if claim.target != evaluation.target:
                raise ValueError("module returned a claim for another target")
            if claim.interpretation not in interpretation_set:
                raise ValueError("claim interpretation is outside the target-local parser view")
            if claim.interpretation in claimed_interpretations:
                raise ValueError(
                    "one target evaluation produced multiple claims for one interpretation"
                )
            claimed_interpretations.add(claim.interpretation)
            if not claim.items:
                raise ValueError("claim items must be non-empty")
            if len(set(claim.items)) != len(claim.items):
                raise ValueError("claim items must be distinct")
            if any(item.target != evaluation.target for item in claim.items):
                raise ValueError("claim item belongs to another target")
            if any(item not in expansion_set for item in claim.items):
                raise ValueError("claim item is outside the target expansion")

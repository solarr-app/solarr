"""Shared title-evidence mechanics; media-specific facts stay in their modules."""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping

from solarr_parser import ParsedRelease, normalize_title

from .claims import LibraryTarget, TargetEvaluation, TargetProvenance

_LATIN_KEY_RE = re.compile(r"[a-z0-9]+")


def alias_key(value: str) -> str:
    """The binding key an alias would claim, or nothing if it is unusable.

    A digits-only binding ('24', '9-1-1') would claim any release whose name
    merely contains that number, so such aliases are dropped.
    """

    key = normalize_title(value)
    return "" if not key or key.isdigit() else key


def distinct_aliases(title: str, candidates: Iterable[str]) -> tuple[str, ...]:
    """Candidates that each add a usable binding beyond the title, in order."""

    seen = {normalize_title(title)}
    aliases: list[str] = []
    for candidate in candidates:
        value = candidate.strip()
        key = alias_key(value)
        if not key or key in seen:
            continue
        seen.add(key)
        aliases.append(value)
    return tuple(aliases)


def script_keys(key: str) -> tuple[str, ...]:
    """A mixed-script key plus its Latin part.

    Bilingual releases state both names in one title ('進撃の巨人 Attack on
    Titan'), and ASCII-only keys always matched them by the Latin name; that
    part stays a key. The non-Latin remainder is not one: in '機動戦士ガンダム
    SEED' it is the parent series' name, and would claim the sequel for it.
    """

    latin_parts: list[str] = _LATIN_KEY_RE.findall(key)
    latin = "".join(latin_parts)
    if latin == key or not latin or latin.isdigit():
        return (key,)
    return (key, latin)


def release_title_keys(release: ParsedRelease) -> frozenset[str]:
    values = (release.title, *release.all_titles)
    return frozenset(
        part
        for value in values
        if value.strip() and (key := normalize_title(value))
        for part in script_keys(key)
    )


def view_names_target(interpretations: tuple[ParsedRelease, ...], bindings: frozenset[str]) -> bool:
    return any(release_title_keys(item) & bindings for item in interpretations)


def interpretation_scope[ScopeT](
    evaluation: TargetEvaluation,
    interpretation: ParsedRelease,
    *,
    bindings: Mapping[str, ScopeT],
    target_is_named_in_view: bool,
) -> tuple[bool, ScopeT | None]:
    """Whether the reading names the target, and what its matched title is scoped to.

    A scope is the module's own value; two titles of different scopes name
    nothing certain.
    """

    stated = release_title_keys(interpretation)
    matched = stated & bindings.keys()
    if stated and not matched:
        return False, None
    if not stated:
        return (
            evaluation.provenance is TargetProvenance.SCOPED and not target_is_named_in_view,
            None,
        )

    scopes = {bindings[key] for key in matched}
    if len(scopes) > 1:
        return False, None
    return True, next(iter(scopes)) if scopes else None


class BindingIndex:
    """Which targets a release names by title, without testing every target.

    A target is named when one of its bindings equals a title key of one of
    the release's neutral readings, or occurs anywhere in the release's
    normalized raw value. Testing that target by target cost a pass over the
    whole library for every feed release; here bindings are keyed once, an
    equal key is one lookup, and the substring test looks up each window of
    the raw value once per distinct binding length. The cost of a lookup
    depends on the release and the binding lengths, not on how many targets
    there are.
    """

    def __init__(self, bindings: Iterable[tuple[LibraryTarget, Iterable[str]]]) -> None:
        self._order: dict[LibraryTarget, int] = {}
        self._holders: dict[str, set[LibraryTarget]] = {}
        for target, keys in bindings:
            self._order.setdefault(target, len(self._order))
            for key in keys:
                # An empty binding never names anything.
                if key:
                    self._holders.setdefault(key, set()).add(target)
        self._keys = frozenset(self._holders)
        self._lengths = sorted({len(key) for key in self._keys})

    @property
    def keys(self) -> frozenset[str]:
        """Every non-empty binding this index holds."""

        return self._keys

    def shared(self, keys: Iterable[str]) -> bool:
        """Whether more than one target binds any of ``keys``."""

        return any(len(self._holders.get(key, ())) > 1 for key in keys)

    def holders(self, key: str) -> tuple[LibraryTarget, ...]:
        """The targets binding ``key``, in the order they were indexed."""

        return tuple(sorted(self._holders.get(key, ()), key=self._order.__getitem__))

    def named(
        self, release_value: str, neutral: tuple[ParsedRelease, ...]
    ) -> tuple[LibraryTarget, ...]:
        """The targets the release names, in the order they were indexed."""

        found: set[LibraryTarget] = set()
        for item in neutral:
            for key in release_title_keys(item):
                found.update(self._holders.get(key, ()))
        raw_key = normalize_title(release_value)
        for length in self._lengths:
            if length > len(raw_key):
                break
            for start in range(len(raw_key) - length + 1):
                found.update(self._holders.get(raw_key[start : start + length], ()))
        return tuple(sorted(found, key=self._order.__getitem__))

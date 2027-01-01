"""Which held title a request means.

External ids decide identity; a name and year never do. Where the ids cannot
settle whether a held title is the one asked for, the answer is
:class:`CannotTell` rather than a guess: a wrong match would hand out another
title, a wrong miss would add the same one twice.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from typing import override

from sqlalchemy import Engine, select

from solarr.library.discovery import normalized_name
from solarr.library.writes import canonical_identifier, held_identifiers
from solarr.media import LibraryTarget
from solarr.media.audiobook import parse_audible_identifier
from solarr.storage.metadata import TargetMetadataStore
from solarr.storage.schema import AudiobookTargetRow, MovieTargetRow, TargetRow, TvTargetRow
from solarr.transaction import store_session
from solarr_plugin_api import MetadataResult

__all__ = ["CannotTell", "HeldTitleFinder"]

#: Where a title's record states its name and year.
_TITLE_ROWS = (MovieTargetRow, TvTargetRow, AudiobookTargetRow)


class CannotTell(ValueError):
    """The ids do not settle which held title is meant. Its text is for the log only."""


@dataclass(frozen=True, slots=True)
class _Held:
    target: LibraryTarget
    title: str
    year: int | None
    ids: frozenset[tuple[str, str]]

    @override
    def __str__(self) -> str:
        return (
            f"{self.target.owner}/{self.target.key} "
            f"{self.title!r} ({self.year}) [{_spelled(self.ids) or 'no ids'}]"
        )


class HeldTitleFinder:
    def __init__(self, engine: Engine, metadata: TargetMetadataStore) -> None:
        #: ``metadata`` is the host's own store: its decoded summaries are
        #: reused, so a title found inside a write parses almost nothing there.
        self._engine = engine
        self._metadata = metadata

    def warm(self) -> None:
        """Decode the stored documents now, so that a write does not have to."""

        self._metadata.summaries()

    def targets_by_identifier(self, owner: str) -> dict[tuple[str, str], frozenset[LibraryTarget]]:
        """Map each canonical external id of ``owner`` to every held target claiming it."""

        found: dict[tuple[str, str], set[LibraryTarget]] = {}
        for one in self._held(owner):
            for identifier in one.ids:
                found.setdefault(identifier, set()).add(one.target)
        return {identifier: frozenset(targets) for identifier, targets in found.items()}

    def find(self, owner: str, metadata: MetadataResult) -> LibraryTarget | None:
        """The owner's title the metadata describes, or None for one it does not hold.

        Reads only, so it may run inside an open write.
        """

        wanted = {canonical_identifier(one) for one in metadata.identifiers}
        held = self._held(owner)
        named = [one for one in held if one.ids & wanted]
        asked = f"{metadata.title!r} ({metadata.year}) [{_spelled(wanted)}]"
        if len(named) > 1:
            raise CannotTell(f"{asked} names several held titles: {_listed(named)}")
        if named:
            return named[0].target
        # The same ASIN spelled with another region, or with none, may well be
        # this recording, whatever either calls it.
        asins = _asins(wanted)
        sold = [one for one in held if asins & _asins(one.ids)]
        if sold:
            raise CannotTell(f"{asked} may be a recording already held: {_listed(sold)}")
        name = normalized_name(metadata.title)
        namespaces = {namespace for namespace, _ in wanted}
        # A namesake with an id of a source the request also states is another
        # title: the two ids differ. Without one the two cannot be compared.
        unclear = [
            one
            for one in held
            if normalized_name(one.title) == name
            and (one.year == metadata.year or one.year is None or metadata.year is None)
            and not namespaces & {namespace for namespace, _ in one.ids}
        ]
        if unclear:
            raise CannotTell(f"{asked} may be a title already held: {_listed(unclear)}")
        return None

    def _held(self, owner: str) -> list[_Held]:
        stored = self._metadata.summaries()
        with store_session(self._engine) as session:
            ids = held_identifiers(session, owner)
            named: dict[str, tuple[str, int | None]] = {}
            for row in _TITLE_ROWS:
                for key, title, year in session.execute(
                    select(TargetRow.target_key, row.title, row.year)
                    .join(row, row.target_id == TargetRow.id)
                    .where(TargetRow.owner == owner)
                ):
                    named[key] = title, year
        return [
            _Held(
                target,
                *named[target.key],
                frozenset(ids[target])
                | {
                    canonical_identifier(one)
                    for one in (stored[target].identifiers if target in stored else ())
                },
            )
            for target in ids
            if target.key in named
        ]


def _asins(ids: Iterable[tuple[str, str]]) -> set[str]:
    """The ASINs among some ids, without the regions they were sold in."""

    return {
        asin
        for namespace, value in ids
        if namespace in ("audible", "asin")
        and (asin := parse_audible_identifier(value)[1]) is not None
    }


def _spelled(ids: Iterable[tuple[str, str]]) -> str:
    return ", ".join(f"{namespace}:{value}" for namespace, value in sorted(ids))


def _listed(held: list[_Held]) -> str:
    return "; ".join(str(one) for one in held)

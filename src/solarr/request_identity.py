"""Which held title a request means.

External ids decide identity; a name and year never do. Where the ids cannot
settle whether a held title is the one asked for, the answer is
:class:`CannotTell` rather than a guess: a wrong match would hand out another
title, a wrong miss would add the same one twice.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import override

from sqlalchemy import Engine, select

from solarr.discovery import normalized_name
from solarr.media import LibraryTarget
from solarr.storage import TargetMetadataStore
from solarr.storage.schema import AudiobookTargetRow, MovieTargetRow, TargetRow, TvTargetRow
from solarr.transaction import store_session
from solarr_plugin_api import MetadataResult

from .library_writes import canonical_identifier, held_identifiers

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
        ids = ", ".join(f"{namespace}:{value}" for namespace, value in sorted(self.ids))
        return (
            f"{self.target.owner}/{self.target.key} "
            f"{self.title!r} ({self.year}) [{ids or 'no ids'}]"
        )


class HeldTitleFinder:
    def __init__(self, engine: Engine) -> None:
        self._engine = engine
        self._metadata = TargetMetadataStore(engine)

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
        # Read before the session below: a store call nested in another inside a
        # write would take the write lock early.
        stored = self._metadata.identifiers(owner)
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
                | {canonical_identifier(one) for one in stored.get(target, ())},
            )
            for target in ids
            if target.key in named
        ]


def _spelled(ids: set[tuple[str, str]]) -> str:
    return ", ".join(f"{namespace}:{value}" for namespace, value in sorted(ids))


def _listed(held: list[_Held]) -> str:
    return "; ".join(str(one) for one in held)

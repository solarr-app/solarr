"""The store behind the surface-scoped compatibility resource ids (ADR-0025).

The mechanism is here; the words are not. Which surfaces exist, what upstream
calls each resource, and which projection a given kind of library record earns
all live in :mod:`solarr.compat.vocabulary`, because they are upstream's facts
rather than storage's (ADR-0018 Decision 5). That module imports nothing, which
is what lets this one depend on it without closing a cycle back through the
compatibility surfaces. ``solarr.storage`` re-exports the pieces a compatibility
mapper needs so it can name a surface and a resource without reaching into a
storage module.

The native-key spelling *is* storage's own and stays here: it is how a library
record is addressed in this database, and upstream has no opinion about it.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session

from solarr.compat.vocabulary import (
    CUSTOM_FORMAT_PROJECTIONS,
    EPISODE,
    EPISODE_FILE,
    FILE_BY_PROJECTED_ITEM,
    FILE_BY_PROJECTED_TARGET,
    FILE_PROJECTIONS,
    MOVIE,
    MOVIE_FILE,
    QUALITY_PROFILE_PROJECTIONS,
    QUALITY_PROFILE_PROJECTIONS_BY_DOMAIN,
    ROOT_FOLDER_BY_CONTENT,
    ROOT_FOLDER_PROJECTIONS,
    SERIES,
    SURFACE_KINDS,
    CompatProjection,
    validated,
)
from solarr.quality import VIDEO_DOMAIN
from solarr.transaction import store_session

from .schema import CompatResourceRow

__all__ = [
    "EPISODE",
    "EPISODE_FILE",
    "MOVIE",
    "MOVIE_FILE",
    "SERIES",
    "CompatProjection",
    "CompatResource",
    "CompatResourceStore",
    "allocate_remote_id",
    "native_item_key",
    "native_target_key",
    "project_custom_format",
    "project_item_file",
    "project_items",
    "project_quality_profile",
    "project_root_folder",
    "retire_custom_format",
    "retire_item_file",
    "retire_item_files",
    "retire_quality_profile",
    "retire_remote_id",
    "retire_root_folder",
    "retire_target",
    "validated",
]

# Keys per `IN (...)` read: well under SQLite's bound-parameter limit.
_KEY_BATCH = 500


@dataclass(frozen=True, slots=True)
class CompatResource:
    """One live projection row."""

    surface: str
    resource: str
    remote_id: int
    native_key: str


def native_target_key(owner: str, target_key: str) -> str:
    """The projected key of a library target.

    The owner is part of the key because target keys are only unique within
    their owning module, and the projection has to survive both modules keying
    a target the same way.
    """

    return f"{owner}/{target_key}"


def native_item_key(target_key: str, item_key: str) -> str:
    """The projected key of one item of a target, and of that item's file.

    An item file has no identity of its own beyond the item it belongs to, so
    it is projected under the same triple; the two live in different
    ``(surface, resource)`` namespaces, which is what keeps their integers
    independent.
    """

    return f"{target_key}/{item_key}"


def allocate_remote_id(session: Session, projection: CompatProjection, native_key: str) -> int:
    """Return this key's live id for the projection, allocating one if it has none.

    Allocation is ``max + 1`` over every row of the pair, retired ones
    included, so a retired integer is never handed out again (ADR-0025
    Decision 5). Re-encountering a key that is already projected returns the
    same integer, which is what makes a re-import not a deletion.
    """

    existing = session.scalar(
        select(CompatResourceRow.remote_id).where(
            CompatResourceRow.surface == projection.surface,
            CompatResourceRow.resource == projection.resource,
            CompatResourceRow.native_key == native_key,
        )
    )
    if existing is not None:
        return existing
    highest = session.scalar(
        select(func.max(CompatResourceRow.remote_id)).where(
            CompatResourceRow.surface == projection.surface,
            CompatResourceRow.resource == projection.resource,
        )
    )
    remote_id = (highest or 0) + 1
    session.add(
        CompatResourceRow(
            surface=projection.surface,
            resource=projection.resource,
            remote_id=remote_id,
            native_key=native_key,
            retired=False,
        )
    )
    session.flush()
    return remote_id


def retire_remote_id(session: Session, projection: CompatProjection, native_key: str) -> None:
    """Turn this key's projection into a tombstone; a key with none is not an error.

    The row stays and keeps reserving its integer forever, while ``native_key``
    is NULLed. Both halves matter: the reserved integer means a tool holding a
    stale reference gets upstream's not-found rather than an unrelated record,
    and the NULL means a genuinely re-created record can be projected again
    without colliding with the ``(surface, resource, native_key)`` constraint —
    SQLite counts each NULL as distinct there.
    """

    row = _live_row(session, projection, native_key)
    if row is None:
        return
    row.retired = True
    row.native_key = None
    session.flush()


def project_items(
    session: Session,
    projection: CompatProjection,
    target_key: str,
    item_keys: Sequence[str],
) -> None:
    """Project a target's items, retiring the ones the target no longer has.

    Replacing a whole aggregate re-states most of its items, so their ids
    survive; an item the new aggregate dropped is a deletion and is retired
    rather than left addressable.
    """

    present = frozenset(native_item_key(target_key, item_key) for item_key in item_keys)
    for stale in _live_keys_under(session, projection, target_key):
        if stale not in present:
            retire_remote_id(session, projection, stale)
    for item_key in item_keys:
        allocate_remote_id(session, projection, native_item_key(target_key, item_key))


def retire_target(
    session: Session,
    projection: CompatProjection,
    item_projection: CompatProjection,
    target_key: str,
) -> None:
    """Retire a target's own projection and every item projected under it."""

    for item in _live_keys_under(session, item_projection, target_key):
        retire_remote_id(session, item_projection, item)
    retire_remote_id(session, projection, target_key)


def project_item_file(session: Session, target_key: str, item_key: str) -> None:
    """Project the file of one item, if any surface addresses that item at all.

    Which file resource applies is read from the projections that already
    exist rather than decided from the owner: a file of a projected item is
    that item's file, a file under a projected target whose items are not
    addressed is that target's file, and content no surface addresses has no
    file id either (ADR-0025 Decisions 3 and 6). Which pairing goes with which
    is :data:`~solarr.compat.vocabulary.FILE_BY_PROJECTED_ITEM` and its
    target-keyed twin; applying them here is what lets the generic file store
    allocate without a media-kind branch.
    """

    projection = _file_projection(session, target_key, item_key)
    if projection is not None:
        allocate_remote_id(session, projection, native_item_key(target_key, item_key))


def retire_item_file(session: Session, target_key: str, item_key: str) -> None:
    key = native_item_key(target_key, item_key)
    for projection in FILE_PROJECTIONS:
        retire_remote_id(session, projection, key)


def retire_item_files(session: Session, target_key: str) -> None:
    """Retire every file projection under one target."""

    for projection in FILE_PROJECTIONS:
        for key in _live_keys_under(session, projection, target_key):
            retire_remote_id(session, projection, key)


def project_root_folder(session: Session, folder_key: str, target_key: str) -> None:
    """Project one root folder onto the surfaces the content under it belongs to.

    A Solarr root folder belongs to no media kind — it is one directory the
    host keeps content in — but the two upstream applications the surfaces
    mirror are separate programs with separate root folder lists, and the
    slice 2.0 capture recorded exactly that: one surface answered ``/tv``
    alone and the other ``/movies`` alone, each as id 1. Projecting every
    folder onto both surfaces would make each of them list directories it has
    nothing in, and would hand out the wrong integers besides.

    So which surface addresses a folder is read off what is stored in it,
    exactly the way :func:`project_item_file` reads a file's resource off the
    projections that already exist rather than off the owner: a folder holding
    a series belongs to the surface that addresses series, a folder holding a
    movie to the one that addresses movies, and a folder
    holding both is addressed by both under two unrelated integers. No caller
    has to know what kind of thing the target is.

    The folder's own key is the native key: a root folder belongs to no owner
    and sits under no target, and ``(surface, resource)`` already scopes it.
    """

    for content, folder in ROOT_FOLDER_BY_CONTENT:
        if _live_row(session, content, target_key) is not None:
            allocate_remote_id(session, folder, folder_key)


def retire_root_folder(session: Session, folder_key: str) -> None:
    for projection in ROOT_FOLDER_PROJECTIONS:
        retire_remote_id(session, projection, folder_key)


def project_custom_format(
    session: Session,
    format_key: str,
    *,
    media_kinds: frozenset[str],
) -> None:
    """Project one custom format onto the surfaces whose media kind it judges.

    See :data:`~solarr.compat.vocabulary.CUSTOM_FORMAT_PROJECTIONS` and
    :data:`~solarr.compat.vocabulary.SURFACE_KINDS`. Allocated on the write
    path for the same reason a profile's id is: a profile read names every
    format by id, so a stored format with no projection would make every
    profile answer a score for a format the client cannot resolve. A format
    whose ``media_kinds`` does not include a surface's kind allocates no id on
    that surface.
    """

    for projection in CUSTOM_FORMAT_PROJECTIONS:
        if SURFACE_KINDS.get(projection.surface) in media_kinds:
            allocate_remote_id(session, projection, format_key)


def retire_custom_format(session: Session, format_key: str) -> None:
    for projection in CUSTOM_FORMAT_PROJECTIONS:
        retire_remote_id(session, projection, format_key)


def retire_custom_format_on(session: Session, surface: str, format_key: str) -> None:
    """Retire one surface's id of a format the other surfaces keep."""

    for projection in CUSTOM_FORMAT_PROJECTIONS:
        if projection.surface == surface:
            retire_remote_id(session, projection, format_key)


def move_custom_format_id(session: Session, surface: str, from_key: str, to_key: str) -> None:
    """Point one surface's id of format ``from_key`` at ``to_key`` instead.

    The integer stays live and keeps its meaning to the client holding it: the
    format that surface wrote, now stored under a key of its own.
    ``to_key`` must not have an id on that surface yet.
    """

    for projection in CUSTOM_FORMAT_PROJECTIONS:
        if projection.surface != surface:
            continue
        row = _live_row(session, projection, from_key)
        if row is not None:
            row.native_key = to_key
            session.flush()


def project_quality_profile(
    session: Session, profile_key: str, *, domain: str = VIDEO_DOMAIN
) -> None:
    """Project one quality profile onto the surfaces mapped to its domain.

    See :data:`~solarr.compat.vocabulary.QUALITY_PROFILE_PROJECTIONS_BY_DOMAIN`.
    """

    for projection in QUALITY_PROFILE_PROJECTIONS_BY_DOMAIN.get(domain, ()):
        allocate_remote_id(session, projection, profile_key)


def retire_quality_profile(session: Session, profile_key: str) -> None:
    for projection in QUALITY_PROFILE_PROJECTIONS:
        retire_remote_id(session, projection, profile_key)


def _file_projection(session: Session, target_key: str, item_key: str) -> CompatProjection | None:
    for content, file in FILE_BY_PROJECTED_ITEM:
        if _live_row(session, content, native_item_key(target_key, item_key)) is not None:
            return file
    for content, file in FILE_BY_PROJECTED_TARGET:
        if _live_row(session, content, target_key) is not None:
            return file
    return None


def _live_row(
    session: Session, projection: CompatProjection, native_key: str
) -> CompatResourceRow | None:
    # No retirement filter is needed: retirement NULLs the key, so a tombstone
    # cannot match one.
    return session.scalar(
        select(CompatResourceRow).where(
            CompatResourceRow.surface == projection.surface,
            CompatResourceRow.resource == projection.resource,
            CompatResourceRow.native_key == native_key,
        )
    )


def _live_keys_under(
    session: Session, projection: CompatProjection, target_key: str
) -> tuple[str, ...]:
    rows = session.scalars(
        select(CompatResourceRow.native_key)
        .where(
            CompatResourceRow.surface == projection.surface,
            CompatResourceRow.resource == projection.resource,
            # autoescape keeps a key containing a LIKE wildcard from matching
            # keys of other targets.
            CompatResourceRow.native_key.startswith(f"{target_key}/", autoescape=True),
        )
        .order_by(CompatResourceRow.remote_id)
    ).all()
    return tuple(key for key in rows if key is not None)


class CompatResourceStore:
    """The projection of every surface, addressed by surface and resource.

    Surface and resource are per-call arguments rather than constructor state
    because one write allocates across several pairs at once — a series and its
    episodes are two namespaces of the same operation.

    This is deliberately not part of ``CompatibilityIndexerStore``: that table
    predates this one, carries an upstream document payload, and numbers with a
    ``max + 1`` that reuses the integer of a deleted resource, which is the one
    semantics this projection must not have (ADR-0025 Consequences).
    """

    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def allocate(self, surface: str, resource: str, native_key: str) -> int:
        projection = validated(surface, resource)
        with store_session(self._engine) as session, session.begin():
            return allocate_remote_id(session, projection, native_key)

    def retire(self, surface: str, resource: str, native_key: str) -> None:
        projection = validated(surface, resource)
        with store_session(self._engine) as session, session.begin():
            retire_remote_id(session, projection, native_key)

    def remote_id(self, surface: str, resource: str, native_key: str) -> int | None:
        projection = validated(surface, resource)
        with store_session(self._engine) as session:
            row = _live_row(session, projection, native_key)
            return None if row is None else row.remote_id

    def remote_ids(self, surface: str, resource: str, native_keys: Iterable[str]) -> dict[str, int]:
        """The live ids of many keys in one read; a key without one is absent.

        One target's items are answered together this way, so a series of a
        thousand episodes costs a read rather than a thousand.
        """

        projection = validated(surface, resource)
        # Retirement NULLs the key, so a tombstone cannot match one (`_live_row`).
        wanted = list(dict.fromkeys(native_keys))
        found: dict[str, int] = {}
        with store_session(self._engine) as session:
            for start in range(0, len(wanted), _KEY_BATCH):
                rows = session.execute(
                    select(CompatResourceRow.native_key, CompatResourceRow.remote_id).where(
                        CompatResourceRow.surface == projection.surface,
                        CompatResourceRow.resource == projection.resource,
                        CompatResourceRow.native_key.in_(wanted[start : start + _KEY_BATCH]),
                    )
                ).all()
                found.update(
                    (native_key, remote_id)
                    for native_key, remote_id in rows
                    if native_key is not None
                )
        return found

    def all_remote_ids(self, surface: str, resource: str) -> dict[str, int]:
        """Every live id of one pair, keyed by native key, in one read.

        A compatibility list answers the whole library, so it reads the pair
        once rather than once per title.
        """

        projection = validated(surface, resource)
        with store_session(self._engine) as session:
            rows = session.execute(
                select(CompatResourceRow.native_key, CompatResourceRow.remote_id).where(
                    CompatResourceRow.surface == projection.surface,
                    CompatResourceRow.resource == projection.resource,
                )
            ).all()
            # Retirement NULLs the key, so a tombstone cannot match one (`_live_row`).
            return {
                native_key: remote_id for native_key, remote_id in rows if native_key is not None
            }

    def native_key(self, surface: str, resource: str, remote_id: int) -> str | None:
        """The key behind an id, or None for an unknown *or* a retired one.

        Both answer the same way on purpose: the caller owes upstream's
        not-found for either, and distinguishing them would only tell a client
        that an id it must not use once existed.
        """

        projection = validated(surface, resource)
        with store_session(self._engine) as session:
            return session.scalar(
                select(CompatResourceRow.native_key).where(
                    CompatResourceRow.surface == projection.surface,
                    CompatResourceRow.resource == projection.resource,
                    CompatResourceRow.remote_id == remote_id,
                    CompatResourceRow.retired.is_(False),
                )
            )

    def entries(self, surface: str, resource: str) -> tuple[CompatResource, ...]:
        """Every live projection of one pair, in id order; tombstones are not entries."""

        projection = validated(surface, resource)
        with store_session(self._engine) as session:
            rows = session.scalars(
                select(CompatResourceRow)
                .where(
                    CompatResourceRow.surface == projection.surface,
                    CompatResourceRow.resource == projection.resource,
                    CompatResourceRow.retired.is_(False),
                )
                .order_by(CompatResourceRow.remote_id)
            ).all()
            return tuple(
                CompatResource(row.surface, row.resource, row.remote_id, row.native_key)
                for row in rows
                if row.native_key is not None
            )

"""Strict persistence for provider-neutral target metadata (ADR-0029)."""

from __future__ import annotations

import json
import logging
from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime
from threading import Lock
from typing import cast

from sqlalchemy import ColumnElement, Engine, Select, case, delete, func, select, update
from sqlalchemy.orm import Session

from solarr.media import LibraryTarget
from solarr.transaction import holds_uncommitted, store_session
from solarr_plugin_api import (
    EpisodeMetadata,
    MetadataAlternateTitle,
    MetadataCollection,
    MetadataCredit,
    MetadataIdentifier,
    MetadataImage,
    MetadataKind,
    MetadataRating,
    MetadataResult,
)

from .generation import METADATA, read_generation
from .schema import TargetMetadataRow
from .snapshot import read_snapshot

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class StoredTargetMetadata:
    target: LibraryTarget
    result: MetadataResult
    provider_instance_key: str
    refreshed: datetime


def _instant(value: datetime) -> datetime:
    aware = value.replace(tzinfo=UTC) if value.tzinfo is None else value
    return aware.astimezone(UTC)


def _identifier(value: MetadataIdentifier) -> dict[str, object]:
    return {"namespace": value.namespace, "value": value.value}


def _serialize(result: MetadataResult) -> str:
    payload: dict[str, object] = {
        "kind": result.kind.value,
        "title": result.title,
        "identifiers": [_identifier(value) for value in result.identifiers],
        "original_title": result.original_title,
        "original_language": result.original_language,
        "original_country": result.original_country,
        "year": result.year,
        "overview": result.overview,
        "runtime_minutes": result.runtime_minutes,
        "genres": list(result.genres),
        "alternate_titles": [
            {"title": value.title, "source": value.source} for value in result.alternate_titles
        ],
        "status": result.status,
        "network": result.network,
        "theatrical_release": _date_text(result.theatrical_release),
        "physical_release": _date_text(result.physical_release),
        "digital_release": _date_text(result.digital_release),
        "images": [{"kind": value.kind, "remote_url": value.remote_url} for value in result.images],
        "website": result.website,
        "trailer_id": result.trailer_id,
        "studio": result.studio,
        "certification": result.certification,
        "keywords": list(result.keywords),
        "ratings": [
            {"source": value.source, "value": value.value, "votes": value.votes}
            for value in result.ratings
        ],
        "collection": (
            None
            if result.collection is None
            else {
                "title": result.collection.title,
                "identifier": _identifier(result.collection.identifier),
                "position": result.collection.position,
            }
        ),
        "credits": [{"role": value.role, "name": value.name} for value in result.credits],
        "publisher": result.publisher,
        "release_date": _date_text(result.release_date),
        "abridged": result.abridged,
        "popularity": result.popularity,
        "episodes": [
            {
                "identifier": _identifier(value.identifier),
                "season": value.season,
                "number": value.number,
                "title": value.title,
                "air_date": _date_text(value.air_date),
                "absolute_number": value.absolute_number,
                "overview": value.overview,
                "runtime_minutes": value.runtime_minutes,
            }
            for value in result.episodes
        ],
    }
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":"), sort_keys=True)


def validate_metadata_result(result: MetadataResult) -> None:
    """Require the complete value to survive the host's strict wire format."""

    try:
        loaded = _deserialize(_serialize(result))
    except (AttributeError, TypeError, ValueError) as error:
        raise ValueError("invalid metadata result") from error
    if loaded != result:
        raise ValueError("metadata result contains values outside the strict contract")


def _date_text(value: date | None) -> str | None:
    return None if value is None else value.isoformat()


_RESULT_KEYS = frozenset(
    (
        "kind",
        "title",
        "identifiers",
        "original_title",
        "original_language",
        "original_country",
        "year",
        "overview",
        "runtime_minutes",
        "genres",
        "alternate_titles",
        "status",
        "network",
        "theatrical_release",
        "physical_release",
        "digital_release",
        "images",
        "website",
        "trailer_id",
        "studio",
        "certification",
        "keywords",
        "ratings",
        "collection",
        "credits",
        "publisher",
        "release_date",
        "abridged",
        "popularity",
        "episodes",
    )
)
_IDENTIFIER_KEYS = frozenset(("namespace", "value"))
_ALT_TITLE_KEYS = frozenset(("title", "source"))
_IMAGE_KEYS = frozenset(("kind", "remote_url"))
_RATING_KEYS = frozenset(("source", "value", "votes"))
_CREDIT_KEYS = frozenset(("role", "name"))
_COLLECTION_KEYS = frozenset(("title", "identifier", "position"))
_EPISODE_KEYS = frozenset(
    (
        "identifier",
        "season",
        "number",
        "title",
        "air_date",
        "absolute_number",
        "overview",
        "runtime_minutes",
    )
)


def _object(value: object, keys: frozenset[str], label: str) -> dict[str, object]:
    if not isinstance(value, dict):
        raise TypeError(f"invalid stored metadata {label}")
    if value.keys() != keys:
        raise ValueError(f"invalid stored metadata {label}")
    return cast("dict[str, object]", value)


def _list(value: object, label: str) -> list[object]:
    if not isinstance(value, list):
        raise TypeError(f"invalid stored metadata {label}")
    return cast("list[object]", value)


def _str(value: object, label: str) -> str:
    if not isinstance(value, str):
        raise TypeError(f"invalid stored metadata {label}")
    return value


def _int(value: object, label: str) -> int:
    if not isinstance(value, int) or isinstance(value, bool):
        raise TypeError(f"invalid stored metadata {label}")
    return value


def _optional_int(value: object, label: str) -> int | None:
    return None if value is None else _int(value, label)


def _optional_bool(value: object, label: str) -> bool | None:
    if value is None:
        return None
    if not isinstance(value, bool):
        raise TypeError(f"invalid stored metadata {label}")
    return value


def _optional_number(value: object, label: str) -> float | None:
    if value is None:
        return None
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        raise TypeError(f"invalid stored metadata {label}")
    return float(value)


def _date(value: object, label: str) -> date | None:
    if value is None:
        return None
    try:
        return date.fromisoformat(_str(value, label))
    except ValueError as error:
        raise ValueError(f"invalid stored metadata {label}") from error


def _strings(value: object, label: str) -> tuple[str, ...]:
    return tuple(_str(item, label) for item in _list(value, label))


def _decode_identifier(value: object) -> MetadataIdentifier:
    item = _object(value, _IDENTIFIER_KEYS, "identifier")
    return MetadataIdentifier(_str(item["namespace"], "namespace"), _str(item["value"], "value"))


def _alternate_title_values(value: object) -> tuple[MetadataAlternateTitle, ...]:
    return tuple(
        MetadataAlternateTitle(
            _str(item["title"], "alternate title"), _str(item["source"], "alternate source")
        )
        for entry in _list(value, "alternate_titles")
        for item in [_object(entry, _ALT_TITLE_KEYS, "alternate title")]
    )


def _deserialize(raw: str, *, with_episodes: bool = True) -> MetadataResult:
    try:
        decoded: object = json.loads(raw)
    except json.JSONDecodeError as error:
        raise ValueError("invalid stored metadata JSON") from error
    if not isinstance(decoded, dict):
        raise TypeError("invalid stored metadata result")
    document = cast("dict[str, object]", decoded)
    # Documents recorded before newer fields were carried lack those keys; they
    # read as unset. Similarly, a summary reader can accept a document even if
    # episodes was omitted.
    legacy: dict[str, object] = {}
    if "original_country" not in document:
        legacy["original_country"] = ""
    if "credits" not in document:
        legacy["credits"] = []
    if "publisher" not in document:
        legacy["publisher"] = ""
    if "release_date" not in document:
        legacy["release_date"] = None
    if "abridged" not in document:
        legacy["abridged"] = None
    if not with_episodes and "episodes" not in document:
        legacy["episodes"] = []
    if legacy:
        document = {**legacy, **document}
    value = _object(document, _RESULT_KEYS, "result")
    alternate_titles = _alternate_title_values(value["alternate_titles"])
    images = tuple(
        MetadataImage(_str(item["kind"], "image kind"), _str(item["remote_url"], "image URL"))
        for entry in _list(value["images"], "images")
        for item in [_object(entry, _IMAGE_KEYS, "image")]
    )
    ratings = tuple(
        MetadataRating(
            _str(item["source"], "rating source"),
            cast("float", _optional_number(item["value"], "rating value")),
            _int(item["votes"], "rating votes"),
        )
        for entry in _list(value["ratings"], "ratings")
        for item in [_object(entry, _RATING_KEYS, "rating")]
    )
    credits = tuple(
        MetadataCredit(_str(item["role"], "credit role"), _str(item["name"], "credit name"))
        for entry in _list(value["credits"], "credits")
        for item in [_object(entry, _CREDIT_KEYS, "credit")]
    )
    collection_value = value["collection"]
    collection: MetadataCollection | None = None
    if collection_value is not None:
        if isinstance(collection_value, dict) and "position" not in collection_value:
            collection_value = {
                **cast("dict[str, object]", collection_value),
                "position": "",
            }
        item = _object(collection_value, _COLLECTION_KEYS, "collection")
        collection = MetadataCollection(
            _str(item["title"], "collection title"),
            _decode_identifier(item["identifier"]),
            _str(item["position"], "collection position"),
        )
    # A series' episode catalog is the bulk of a document; a reader that
    # needs only the work's own facts still checks the list shape, then skips
    # building per-episode records.
    raw_episodes = _list(value["episodes"], "episodes")
    episodes = (
        ()
        if not with_episodes
        else tuple(
            EpisodeMetadata(
                _decode_identifier(item["identifier"]),
                _int(item["season"], "episode season"),
                _int(item["number"], "episode number"),
                _str(item["title"], "episode title"),
                _date(item["air_date"], "episode air date"),
                _optional_int(item["absolute_number"], "episode absolute number"),
                _str(item["overview"], "episode overview"),
                _optional_int(item["runtime_minutes"], "episode runtime"),
            )
            for entry in raw_episodes
            for item in [_object(entry, _EPISODE_KEYS, "episode")]
        )
    )
    try:
        kind = MetadataKind(_str(value["kind"], "kind"))
    except ValueError as error:
        raise ValueError("invalid stored metadata kind") from error
    return MetadataResult(
        kind=kind,
        title=_str(value["title"], "title"),
        identifiers=tuple(
            _decode_identifier(item) for item in _list(value["identifiers"], "identifiers")
        ),
        original_title=_str(value["original_title"], "original title"),
        original_language=_str(value["original_language"], "original language"),
        original_country=_str(value["original_country"], "original country"),
        year=_optional_int(value["year"], "year"),
        overview=_str(value["overview"], "overview"),
        runtime_minutes=_optional_int(value["runtime_minutes"], "runtime"),
        genres=_strings(value["genres"], "genres"),
        alternate_titles=alternate_titles,
        status=_str(value["status"], "status"),
        network=_str(value["network"], "network"),
        theatrical_release=_date(value["theatrical_release"], "theatrical release"),
        physical_release=_date(value["physical_release"], "physical release"),
        digital_release=_date(value["digital_release"], "digital release"),
        images=images,
        website=_str(value["website"], "website"),
        trailer_id=_str(value["trailer_id"], "trailer id"),
        studio=_str(value["studio"], "studio"),
        certification=_str(value["certification"], "certification"),
        keywords=_strings(value["keywords"], "keywords"),
        ratings=ratings,
        collection=collection,
        credits=credits,
        publisher=_str(value["publisher"], "publisher"),
        release_date=_date(value["release_date"], "release date"),
        abridged=_optional_bool(value["abridged"], "abridged"),
        popularity=_optional_number(value["popularity"], "popularity"),
        episodes=episodes,
    )


def _poster_url(raw: str) -> str:
    """The poster URL inside one stored document, without rebuilding it.

    A deliberately narrow read of the same wire form :func:`_serialize` writes.
    Anything malformed answers ``""``: a row whose artwork cannot be read is a
    row with no artwork to show, not a library page that fails to load.
    """

    try:
        decoded: object = json.loads(raw)
    except json.JSONDecodeError:
        return ""
    if not isinstance(decoded, dict):
        return ""
    images = cast(dict[str, object], decoded).get("images")
    if not isinstance(images, list):
        return ""
    for entry in cast(list[object], images):
        if not isinstance(entry, dict):
            continue
        image = cast(dict[str, object], entry)
        url = image.get("remote_url")
        if image.get("kind") == "poster" and isinstance(url, str):
            return url
    return ""


#: Ids per ``IN`` list, well under SQLite's bound-parameter limit.
_ID_CHUNK = 500


@dataclass(frozen=True, slots=True)
class _HeldSummaries:
    """Decoded summaries as of one metadata generation.

    ``rows`` keeps every stored row's revision, target and decoded document
    (``None`` when it could not be read) by row id, so the next read decodes
    only what changed; ``found`` is the readable documents by target.
    """

    generation: int
    rows: dict[int, tuple[int, LibraryTarget, MetadataResult | None]]
    found: dict[LibraryTarget, MetadataResult]


@dataclass(frozen=True, slots=True)
class _Unreadable:
    """A stored document that could not be decoded, and why.

    The error's type and arguments, not the error: raising one held exception
    on every read would grow its traceback by each reader's frames.
    """

    kind: type[TypeError | ValueError]
    arguments: tuple[object, ...]


@dataclass(frozen=True, slots=True)
class _HeldDocuments:
    """One owner's whole decoded documents as of one metadata generation.

    ``rows`` keeps every stored row's revision and its value by row id, so the
    next read decodes only the rows whose revision moved.
    """

    generation: int
    rows: dict[int, tuple[int, StoredTargetMetadata | _Unreadable]]


def alternate_titles(session: Session, owner: str, keys: Select[str]) -> dict[str, tuple[str, ...]]:
    """The alternate titles recorded for an owner's targets under ``keys``.

    Read inside SQLite: this runs on every load of the owner's library.
    """

    document = TargetMetadataRow.result_json
    valid = func.json_valid(document) == 1
    found: dict[str, tuple[str, ...]] = {}
    for key, shape, stated in session.execute(
        select(
            TargetMetadataRow.target_key,
            case((valid, func.json_type(document))),
            case((valid, func.json_extract(document, "$.alternate_titles"))),
        ).where(TargetMetadataRow.owner == owner, TargetMetadataRow.target_key.in_(keys))
    ):
        try:
            if shape != "object":
                raise ValueError("invalid stored metadata JSON")
            # A document recorded before the field was carried states none.
            titles = _alternate_title_values([] if stated is None else json.loads(stated))
        except (TypeError, ValueError) as error:
            logger.info(
                "metadata of %s/%s is unreadable, so it adds no alias: %s", owner, key, error
            )
            continue
        found[key] = tuple(title.title for title in titles)
    return found


class TargetMetadataStore:
    def __init__(self, engine: Engine) -> None:
        self._engine = engine
        # The summaries decoded last and the metadata generation they were
        # read at; decoding every document was most of a list read.
        self._summaries: _HeldSummaries | None = None
        self._summaries_lock = Lock()
        self._documents: dict[str, _HeldDocuments] = {}
        self._documents_lock = Lock()

    def record(self, value: StoredTargetMetadata) -> StoredTargetMetadata:
        with store_session(self._engine) as session, session.begin():
            return self._record(session, value)

    def _record(self, session: Session, value: StoredTargetMetadata) -> StoredTargetMetadata:
        """Record metadata using a transaction owned by the caller."""

        if not value.provider_instance_key.strip():
            raise ValueError("metadata provider instance key must be non-blank")
        raw = _serialize(value.result)
        # Parsing our own wire form here makes serialization drift fail before a
        # row is committed, rather than on the first later read.
        validate_metadata_result(value.result)
        row = session.scalar(select(TargetMetadataRow).where(*self._match(value.target)))
        if row is None:
            row = TargetMetadataRow(owner=value.target.owner, target_key=value.target.key)
            session.add(row)
        row.provider_instance_key = value.provider_instance_key
        row.refreshed = _instant(value.refreshed).replace(tzinfo=None)
        row.result_json = raw
        session.flush()
        return self._value(row)

    def get(self, target: LibraryTarget) -> StoredTargetMetadata | None:
        with store_session(self._engine) as session:
            row = session.scalar(select(TargetMetadataRow).where(*self._match(target)))
            return None if row is None else self._value(row)

    def summary(self, target: LibraryTarget) -> MetadataResult | None:
        """One target's recorded metadata without its episode catalog, or None if absent/unreadable."""

        with store_session(self._engine) as session:
            raw = session.scalar(select(TargetMetadataRow.result_json).where(*self._match(target)))
            if raw is None:
                return None
            try:
                return _deserialize(raw, with_episodes=False)
            except (TypeError, ValueError):
                return None

    def identifiers(self, owner: str) -> dict[LibraryTarget, tuple[MetadataIdentifier, ...]]:
        """The ids each of one owner's stored documents states.

        Read inside SQLite, so no series' episode catalog is decoded. A document
        whose ids cannot be read is left out.
        """

        document = TargetMetadataRow.result_json
        valid = func.json_valid(document) == 1
        found: dict[LibraryTarget, tuple[MetadataIdentifier, ...]] = {}
        with store_session(self._engine) as session:
            for key, shape, stated in session.execute(
                select(
                    TargetMetadataRow.target_key,
                    case((valid, func.json_type(document))),
                    case((valid, func.json_extract(document, "$.identifiers"))),
                ).where(TargetMetadataRow.owner == owner)
            ):
                try:
                    if shape != "object" or stated is None:
                        raise ValueError("invalid stored metadata JSON")
                    ids = tuple(
                        _decode_identifier(one) for one in _list(json.loads(stated), "identifiers")
                    )
                except (TypeError, ValueError) as error:
                    logger.info("metadata of %s/%s states no readable ids: %s", owner, key, error)
                    continue
                found[LibraryTarget(owner, key)] = ids
        return found

    def original_language(self, target: LibraryTarget) -> str:
        """The original language one target's provider stated, or ``""``.

        Read inside SQLite: a series' document holds its whole episode catalog,
        and this is asked for every release judgement. Text that is not JSON
        states nothing; the rest of the document is not checked here.
        """

        document = TargetMetadataRow.result_json
        with store_session(self._engine) as session:
            stated: object = session.scalar(
                select(
                    case(
                        (
                            func.json_valid(document) == 1,
                            func.json_extract(document, "$.original_language"),
                        )
                    )
                ).where(*self._match(target))
            )
            return stated if isinstance(stated, str) else ""

    def for_owner(self, owner: str) -> dict[LibraryTarget, StoredTargetMetadata]:
        """Every stored document of one owner's targets, in one read.

        A compatibility list answers each title's metadata, so it reads them
        together rather than once per title. The decoded documents are
        reused until a metadata write moves the generation, and then only the
        rows whose revision moved are decoded again: decoding every
        document was most of a compatibility list at ten thousand titles. A
        document that cannot be read fails the read, as it always has. Callers
        look documents up by target; the mapping's order is row order.
        """

        found: dict[LibraryTarget, StoredTargetMetadata] = {}
        for _, value in self._held_documents(owner).rows.values():
            if isinstance(value, _Unreadable):
                raise value.kind(*value.arguments)
            found[value.target] = value
        return found

    def _held_documents(self, owner: str) -> _HeldDocuments:
        # Held per owner, so a movie list never decodes a series catalog.
        with self._documents_lock:
            held = self._documents.get(owner)
            with read_snapshot(self._engine) as session:
                generation = read_generation(session, METADATA)
                if held is not None and held.generation == generation:
                    return held
                # The revision moves with the document and its target only, so
                # the columns that change without it are read for every row.
                listed = session.execute(
                    select(
                        TargetMetadataRow.id,
                        TargetMetadataRow.owner,
                        TargetMetadataRow.target_key,
                        TargetMetadataRow.revision,
                        TargetMetadataRow.provider_instance_key,
                        TargetMetadataRow.refreshed,
                    )
                    .where(TargetMetadataRow.owner == owner)
                    .order_by(TargetMetadataRow.id)
                ).all()
                kept = {} if held is None else held.rows
                stale = [row.id for row in listed if kept.get(row.id, (-1,))[0] != row.revision]
                documents: dict[int, str] = {}
                for start in range(0, len(stale), _ID_CHUNK):
                    documents.update(
                        session.execute(
                            select(TargetMetadataRow.id, TargetMetadataRow.result_json).where(
                                TargetMetadataRow.id.in_(stale[start : start + _ID_CHUNK])
                            )
                        ).all()
                    )
            rows: dict[int, tuple[int, StoredTargetMetadata | _Unreadable]] = {}
            for row in listed:
                target = LibraryTarget(row.owner, row.target_key)
                refreshed = row.refreshed.replace(tzinfo=UTC)
                raw = documents.get(row.id)
                value: StoredTargetMetadata | _Unreadable
                if raw is None:
                    value = kept[row.id][1]
                    if isinstance(value, StoredTargetMetadata) and (
                        value.provider_instance_key != row.provider_instance_key
                        or value.refreshed != refreshed
                    ):
                        value = replace(
                            value,
                            provider_instance_key=row.provider_instance_key,
                            refreshed=refreshed,
                        )
                else:
                    try:
                        value = StoredTargetMetadata(
                            target, _deserialize(raw), row.provider_instance_key, refreshed
                        )
                    except (TypeError, ValueError) as error:
                        value = _Unreadable(type(error), error.args)
                rows[row.id] = (row.revision, value)
            answer = _HeldDocuments(generation, rows)
            # A rolled-back write can reuse the count and revisions read here.
            if not holds_uncommitted(self._engine):
                self._documents[owner] = answer
            return answer

    def refreshed_all(self) -> dict[LibraryTarget, datetime]:
        """When each target's metadata was last read, in one column-only query.

        A refresh pass asks this of every title; decoding each stored document
        (a series' whole episode catalog) to read one timestamp would be the
        bulk of the pass's database work.
        """

        with store_session(self._engine) as session:
            rows = session.execute(
                select(
                    TargetMetadataRow.owner,
                    TargetMetadataRow.target_key,
                    TargetMetadataRow.refreshed,
                )
            ).all()
            return {
                LibraryTarget(owner, key): refreshed.replace(tzinfo=UTC)
                for owner, key, refreshed in rows
            }

    def poster_url(self, target: LibraryTarget) -> str:
        """The provider URL of one target's poster, or ``""`` where it has none."""

        with store_session(self._engine) as session:
            row = session.scalar(select(TargetMetadataRow).where(*self._match(target)))
            return "" if row is None else _poster_url(row.result_json)

    def summaries(self) -> dict[LibraryTarget, MetadataResult]:
        """Every recorded document without its episode catalog, in one read.

        The combined library shows and sorts by provider facts (status,
        network or studio, ratings, release dates, artwork) for every row; a
        query per row is the difference between one read and five hundred. A
        document that cannot be read is left out, so it reads as a title no
        provider has answered for rather than a library page that fails.

        The decoded documents are reused until a metadata write moves the
        generation, which is read in the snapshot the documents are read in.
        After a write only the rows whose id or revision moved are read and
        decoded again: a refresh pass writes one title at a time.
        """

        with self._summaries_lock:
            held = self._summaries
            with read_snapshot(self._engine) as session:
                generation = read_generation(session, METADATA)
                if held is not None and held.generation == generation:
                    return dict(held.found)
                listed = session.execute(
                    select(
                        TargetMetadataRow.id,
                        TargetMetadataRow.owner,
                        TargetMetadataRow.target_key,
                        TargetMetadataRow.revision,
                    )
                ).all()
                kept = {} if held is None else held.rows
                stale = [row.id for row in listed if kept.get(row.id, (-1,))[0] != row.revision]
                documents: dict[int, str] = {}
                for start in range(0, len(stale), _ID_CHUNK):
                    documents.update(
                        session.execute(
                            select(TargetMetadataRow.id, TargetMetadataRow.result_json).where(
                                TargetMetadataRow.id.in_(stale[start : start + _ID_CHUNK])
                            )
                        ).all()
                    )
            rows: dict[int, tuple[int, LibraryTarget, MetadataResult | None]] = {}
            for row in listed:
                raw = documents.get(row.id)
                if raw is None:
                    rows[row.id] = kept[row.id]
                    continue
                try:
                    decoded: MetadataResult | None = _deserialize(raw, with_episodes=False)
                except (TypeError, ValueError):
                    decoded = None
                rows[row.id] = (row.revision, LibraryTarget(row.owner, row.target_key), decoded)
            found = {target: result for _, target, result in rows.values() if result is not None}
            # A rolled-back write can reuse the count and revisions read here.
            if not holds_uncommitted(self._engine):
                self._summaries = _HeldSummaries(generation, rows, found)
            return dict(found)

    def mark_checked(self, targets: Sequence[LibraryTarget], refreshed: datetime) -> None:
        """Advance ``refreshed`` for targets confirmed unchanged without touching their documents."""

        if not targets:
            return
        moment = _instant(refreshed).replace(tzinfo=None)
        with store_session(self._engine) as session, session.begin():
            for target in targets:
                session.execute(
                    update(TargetMetadataRow).where(*self._match(target)).values(refreshed=moment)
                )

    def forget(self, target: LibraryTarget) -> None:
        with store_session(self._engine) as session, session.begin():
            session.execute(delete(TargetMetadataRow).where(*self._match(target)))

    @staticmethod
    def _match(target: LibraryTarget) -> tuple[ColumnElement[bool], ...]:
        return (
            TargetMetadataRow.owner == target.owner,
            TargetMetadataRow.target_key == target.key,
        )

    @staticmethod
    def _value(row: TargetMetadataRow) -> StoredTargetMetadata:
        return StoredTargetMetadata(
            LibraryTarget(row.owner, row.target_key),
            _deserialize(row.result_json),
            row.provider_instance_key,
            row.refreshed.replace(tzinfo=UTC),
        )

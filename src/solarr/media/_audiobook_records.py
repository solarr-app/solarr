"""Audiobook records, their editions, and what identifies a recording."""

from __future__ import annotations

from collections.abc import Collection
from dataclasses import dataclass
from datetime import date

from solarr_parser import normalize_title
from solarr_plugin_api import MetadataResult

from ._audiobook_files import normalize_asin
from ._audiobook_names import normalize_isbn
from .claims import LibraryTarget, MediaItem

#: What a reader calls one of these targets. A presentation word, not identity.
PRESENTATION_KIND = "audiobook"
#: What a media server calls one, as cleanup matches it.
EXTERNAL_KIND = "audiobook"


@dataclass(frozen=True, slots=True)
class AudiobookEdition:
    item: MediaItem
    aliases: tuple[str, ...] = ()
    is_default: bool = False
    language: str = ""
    abridged: bool | None = None
    runtime_minutes: int | None = None
    release_date: date | None = None
    audible_asin: str | None = None
    audible_region: str | None = None
    narrators: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class AudiobookRecord:
    """In-memory audiobook record."""

    target: LibraryTarget
    title: str
    aliases: tuple[str, ...]
    year: int | None
    editions: tuple[AudiobookEdition, ...]
    author: str = ""
    narrator: str = ""
    series: str = ""
    series_position: str = ""
    asin: str | None = None
    isbn: str | None = None
    abridged: bool | None = None
    release_date: date | None = None
    #: One entry per author: a name may hold a comma, so ``author`` is not split.
    authors: tuple[str, ...] = ()
    #: Stored on ``target_metadata`` alone, and read with the record.
    publisher: str = ""

    def __post_init__(self) -> None:
        if not self.authors and self.author.strip():
            object.__setattr__(self, "authors", (self.author,))
        if not self.title.strip():
            raise ValueError("audiobook title must be non-blank")
        if not self.editions:
            raise ValueError("audiobook target must expand to at least one item")
        item_keys: set[str] = set()
        default_count = 0
        for edition in self.editions:
            if edition.item.target != self.target:
                raise ValueError("audiobook edition item belongs to another target")
            if edition.item.key in item_keys:
                raise ValueError("duplicate audiobook item key")
            item_keys.add(edition.item.key)
            if edition.is_default:
                default_count += 1
        if default_count != 1:
            raise ValueError("audiobook target must have exactly one default edition")


@dataclass(frozen=True, slots=True)
class AudiobookState:
    record: AudiobookRecord
    default: MediaItem
    editions: dict[str, MediaItem]
    title_bindings: frozenset[str]
    asin: str | None
    isbn: str | None


def parse_audible_identifier(value: str) -> tuple[str | None, str | None]:
    """Split an Audible ``<region>:<asin>`` (or bare ``<asin>``) identifier."""

    if ":" in value:
        region, asin = value.split(":", 1)
        norm_region = region.strip().casefold() or None
        return norm_region, normalize_asin(asin)
    return None, normalize_asin(value)


def audible_identity(metadata: MetadataResult) -> tuple[str | None, str | None]:
    """Return the ``(region, asin)`` pair from Audible or fallback ASIN identifiers."""

    for identifier in metadata.identifiers:
        if identifier.namespace.casefold() == "audible":
            region, asin = parse_audible_identifier(identifier.value)
            if asin is not None:
                return region, asin
    for identifier in metadata.identifiers:
        if identifier.namespace.casefold() == "asin":
            region, asin = parse_audible_identifier(identifier.value)
            if asin is not None:
                return region, asin
    return None, None


def audible_identities(metadata: MetadataResult) -> tuple[tuple[str | None, str], ...]:
    """Every ``(region, asin)`` the metadata states."""

    found: list[tuple[str | None, str]] = []
    for identifier in metadata.identifiers:
        if identifier.namespace.casefold() in ("audible", "asin"):
            region, asin = parse_audible_identifier(identifier.value)
            if asin is not None:
                found.append((region, asin))
    return tuple(found)


def same_recording(identity: tuple[str | None, str], region: str | None, asin: str | None) -> bool:
    """Whether an edition's ids are the stated ones; an unstated region matches any."""

    stated_region, stated_asin = identity
    if asin is None or normalize_asin(asin) != stated_asin:
        return False
    return stated_region is None or not region or region.strip().casefold() == stated_region


def default_edition(record: AudiobookRecord) -> AudiobookEdition:
    return next(edition for edition in record.editions if edition.is_default)


def record_narrators(record: AudiobookRecord) -> tuple[str, ...]:
    """The default recording's narrators, one entry each."""

    default = default_edition(record)
    if default.narrators:
        return default.narrators
    return (record.narrator,) if record.narrator.strip() else ()


def narrated_title(record: AudiobookRecord) -> str:
    """The title with who reads it: what tells two recordings of a book apart."""

    narrators = record_narrators(record)
    if not narrators:
        return record.title
    others = " and others" if len(narrators) > 1 else ""
    return f"{record.title} ({narrators[0]}{others})"


def record_identifiers(record: AudiobookRecord) -> dict[str, str]:
    identifiers: dict[str, str] = {}
    if record.asin:
        identifiers["asin"] = record.asin
    if record.isbn:
        identifiers["isbn"] = record.isbn
    return identifiers


def edition_release_date(record: AudiobookRecord, edition: AudiobookEdition) -> date | None:
    return edition.release_date or (record.release_date if edition.is_default else None)


def edition_abridged(record: AudiobookRecord, edition: AudiobookEdition) -> bool | None:
    if edition.abridged is None and edition.is_default:
        return record.abridged
    return edition.abridged


def build_state(
    owner: str, record: AudiobookRecord, existing_keys: Collection[str]
) -> AudiobookState:
    if record.target.owner != owner:
        raise ValueError("audiobook record target belongs to another module")
    if record.target.key in existing_keys:
        raise ValueError(f"duplicate target key: {record.target.key!r}")
    default: MediaItem | None = None
    edition_index: dict[str, MediaItem] = {}
    bindings: set[str] = set()
    title_key = normalize_title(record.title)
    if title_key:
        bindings.add(title_key)
    for alias in record.aliases:
        key = normalize_title(alias)
        if not key:
            raise ValueError("audiobook alias must be non-blank")
        bindings.add(key)
    for edition in record.editions:
        if edition.is_default:
            default = edition.item
        for alias in edition.aliases:
            key = normalize_title(alias)
            if not key:
                raise ValueError("edition alias must be non-blank")
            if key in edition_index:
                raise ValueError(f"ambiguous edition binding: {alias!r}")
            edition_index[key] = edition.item
    assert default is not None
    return AudiobookState(
        record=record,
        default=default,
        editions=edition_index,
        title_bindings=frozenset(bindings),
        asin=normalize_asin(record.asin),
        isbn=normalize_isbn(record.isbn),
    )

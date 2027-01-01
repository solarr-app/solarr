"""Pure in-memory audiobook target and edition claim module."""

from __future__ import annotations

import os
import re
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import replace
from datetime import date
from pathlib import Path, PurePosixPath

from solarr.media.acquisition_content import TransferNotVisible
from solarr.media.info import VIDEO_SUFFIXES, MediaFacts
from solarr.quality.definitions import grade_audio_facts
from solarr_parser import Revision
from solarr_plugin_api import (
    SEARCH_KIND_AUDIOBOOK,
    IndexerQuery,
    MetadataIdentifier,
    MetadataResult,
    Release,
    ReleaseNfo,
)

from ._audiobook_files import (
    AUDIO_SUFFIXES,
    PART_FOLDER_RE,
    disc_numbers,
    folder_disc,
    normalize_asin,
    tag_asin,
    tag_int,
)
from ._audiobook_matching import BookIndex, matched_book
from ._audiobook_names import extract_identifiers
from ._audiobook_naming import (
    AUTHOR_FOLDER,
    BOOK_FOLDER,
    NAMING,
    PART_FILE,
    SERIES_BOOK_FOLDER,
    SERIES_FOLDER,
    SINGLE_FILE,
    AudiobookNaming,
    render_layout,
    render_unit_layout,
)
from ._audiobook_productions import only_states_a_production
from ._audiobook_reader import (
    DEFAULT_AUDIOBOOK_READER,
    GENERIC_TRACK_STEM_RE,
    AudiobookReading,
    AudiobookReleaseReader,
    clean_segment_title,
    path_candidates,
    release_name,
)
from ._audiobook_records import (
    EXTERNAL_KIND,
    PRESENTATION_KIND,
    AudiobookEdition,
    AudiobookRecord,
    AudiobookState,
    audible_identities,
    audible_identity,
    build_state,
    default_edition,
    edition_abridged,
    edition_release_date,
    narrated_title,
    parse_audible_identifier,
    same_recording,
)
from ._audiobook_units import group_audio_paths, manual_units
from ._audiobook_verification import settle, verify
from ._naming import FileFacts, resolve_values
from ._search_text import clean_search_title, respelled
from .availability import Availability
from .claims import (
    LibraryTarget,
    MediaClaim,
    MediaItem,
    MonitoringChange,
    TargetEvaluation,
    TargetProvenance,
    UnitVerdict,
    WantedExclusions,
)
from .cleanup import CleanupDescriptor, CleanupItem
from .content import (
    ImportLayout,
    ImportUnit,
    TitleReading,
    UnitCompleteness,
    UnitPart,
    _relative_posix,
)
from .presentation import (
    ItemGroup,
    ItemPresentation,
    TargetFacts,
    TargetPresentation,
    sort_key,
)
from .reader import ReleaseReader, ReleaseReading
from .requesting import RequestablePartItem

__all__ = [
    "AUDIO_SUFFIXES",
    "AUTHOR_FOLDER",
    "BOOK_FOLDER",
    "DEFAULT_AUDIOBOOK_READER",
    "EXTERNAL_KIND",
    "NAMING",
    "PART_FILE",
    "PRESENTATION_KIND",
    "SERIES_BOOK_FOLDER",
    "SERIES_FOLDER",
    "SINGLE_FILE",
    "AudiobookEdition",
    "AudiobookModule",
    "AudiobookNaming",
    "AudiobookReading",
    "AudiobookRecord",
    "AudiobookReleaseReader",
    "audible_identity",
    "parse_audible_identifier",
]

#: Where a title's subtitle or series note starts.
_MAIN_TITLE_RE = re.compile(r"[:(\[]")
#: What joined a title to a name removed from its start or end.
_TITLE_JOINERS = " \t.:,-–—"
#: Folders that hold a film's or a series' music.
_SOUND_FOLDERS = frozenset({"theme-music", "soundtrack", "soundtracks", "ost"})


def _main_title(title: str) -> str:
    return _MAIN_TITLE_RE.split(title, maxsplit=1)[0].strip()


def _search_parts(record: AudiobookRecord) -> tuple[str, str]:
    """The author, and the main title without the author's name in it.

    An indexer that wants every word finds little for a name sent twice, and
    many index neither ``Orwell's`` nor its ``s`` as ``Orwell``, so the
    possessive goes with the name: ``George Orwell`` and ``1984``.
    """

    title, author = record.title, record.authors[0] if record.authors else ""
    main = _main_title(title) or title
    words = author.replace(".", " ").split()
    if not words:
        return "", main
    name = r"[\s.]+".join(re.sub("['’]", "['’]", re.escape(word)) for word in words)
    named = re.compile(rf"(?<!\w){name}(?:\.?['’]s?)?(?!\w)", re.IGNORECASE)
    if named.search(main) is None:
        return author, main
    rest = _without(named, main)
    # A title that is only the name is told apart by its subtitle, if it has one.
    return author, rest or _main_title(_without(named, title))


def _joined(author: str, title: str) -> str:
    return f"{author} {title}".strip()


def _without(named: re.Pattern[str], title: str) -> str:
    words = named.sub(" ", title).split()
    return " ".join(word for word in words if re.search(r"\w", word)).strip(_TITLE_JOINERS)


class AudiobookModule:
    """Resolve audiobook paths, ABS layouts, grouping, and presentations."""

    content_suffixes: frozenset[str] = AUDIO_SUFFIXES
    content_noun = "audio"
    #: Audio beside a video is its theme, soundtrack or extra.
    yields_to: frozenset[str] = VIDEO_SUFFIXES

    def ignored_beside(self, path: Path) -> tuple[Path, ...]:
        """A ``theme.*`` file's own folder, and the folder holding each theme or
        soundtrack folder above it. A book may be called either."""

        own = (path.parent,) if path.stem.casefold() == "theme" else ()
        return own + tuple(
            folder.parent for folder in path.parents if folder.name.casefold() in _SOUND_FOLDERS
        )

    def __init__(
        self,
        owner: str,
        records: tuple[AudiobookRecord, ...],
        naming: Mapping[str, str] | None = None,
        *,
        reader: ReleaseReader = DEFAULT_AUDIOBOOK_READER,
    ) -> None:
        if not owner.strip():
            raise ValueError("module owner must be non-blank")
        self._owner = owner
        self._reader = reader
        self._naming = resolve_values(NAMING.fields, naming)
        self._states: dict[str, AudiobookState] = {}
        for record in records:
            self._states[record.target.key] = build_state(owner, record, self._states)
        # Built when a release name is first matched.
        self._index: BookIndex | None = None

    def _books(self) -> BookIndex:
        if self._index is None:
            self._index = BookIndex(map(matched_book, self._states.values()))
        return self._index

    @property
    def owner(self) -> str:
        return self._owner

    @property
    def reader(self) -> ReleaseReader:
        return self._reader

    @property
    def feed_categories(self) -> tuple[int, ...]:
        """Newznab Audio/Audiobook category."""

        return (3030,)

    @property
    def feed_kinds(self) -> tuple[str, ...]:
        return (SEARCH_KIND_AUDIOBOOK,)

    def targets(self) -> tuple[LibraryTarget, ...]:
        return tuple(state.record.target for state in self._states.values())

    def parser_context(self, target: LibraryTarget) -> object:
        return self._state(target).record.title

    def possible_targets(
        self, release_value: str, neutral: tuple[ReleaseReading, ...]
    ) -> tuple[LibraryTarget, ...]:
        normalized = release_value.replace("\\", "/")
        if PurePosixPath(normalized).suffix.lower() in VIDEO_SUFFIXES:
            return ()
        asin: str | None = None
        isbn: str | None = None
        candidate_keys: set[str] = set()
        for reading in neutral:
            if (name := release_name(reading)) is not None:
                return tuple(
                    self._states[key].record.target for key in self._books().discover(name)
                )
        if neutral:
            for reading in neutral:
                detail = reading.detail
                if not isinstance(detail, AudiobookReading):
                    continue
                if asin is None and detail.asin is not None:
                    asin = detail.asin
                if isbn is None and detail.isbn is not None:
                    isbn = detail.isbn
                candidate_keys.update(detail.candidates)
        elif PurePosixPath(normalized).suffix.lower() in AUDIO_SUFFIXES:
            asin, isbn = extract_identifiers(normalized)
            found, _year = path_candidates(PurePosixPath(normalized))
            candidate_keys.update(found)
        matched: list[LibraryTarget] = []
        for state in self._states.values():
            if (
                (asin is not None and state.asin == asin)
                or (isbn is not None and state.isbn == isbn)
                or bool(candidate_keys & state.title_bindings)
            ):
                matched.append(state.record.target)
        return tuple(matched)

    def expand(self, target: LibraryTarget) -> tuple[MediaItem, ...]:
        return tuple(edition.item for edition in self._state(target).record.editions)

    def claims(
        self,
        evaluation: TargetEvaluation,
        interpretations: tuple[ReleaseReading, ...],
    ) -> frozenset[MediaClaim]:
        state = self._state(evaluation.target)
        record = state.record
        claims: set[MediaClaim] = set()
        for reading in interpretations:
            detail = reading.detail
            if not isinstance(detail, AudiobookReading):
                continue
            if detail.name is not None:
                if self._books().names(record.target.key, detail.name):
                    claims.add(MediaClaim(record.target, reading, (state.default,)))
                continue
            asin_match = (
                detail.asin is not None and state.asin is not None and detail.asin == state.asin
            )
            isbn_match = (
                detail.isbn is not None and state.isbn is not None and detail.isbn == state.isbn
            )
            id_match = asin_match or isbn_match
            if detail.asin is not None and state.asin is not None and not asin_match:
                continue
            if detail.isbn is not None and state.isbn is not None and not isbn_match:
                continue
            if (
                not id_match
                and detail.year is not None
                and record.year is not None
                and detail.year != record.year
            ):
                continue
            candidate_set = frozenset(detail.candidates)
            title_match = bool(candidate_set & state.title_bindings)
            scoped_bare = evaluation.provenance is TargetProvenance.SCOPED and not detail.candidates
            if not id_match and not title_match and not scoped_bare:
                continue
            item = state.default
            for key in detail.candidates:
                matched_edition = state.editions.get(key)
                if matched_edition is not None:
                    item = matched_edition
                    break
            claims.add(MediaClaim(record.target, reading, (item,)))
        return frozenset(claims)

    def select(
        self, target: LibraryTarget, claims: frozenset[MediaClaim]
    ) -> tuple[MediaClaim, ...]:
        state = self._state(target)
        named = frozenset(state.editions.values())

        def rank(claim: MediaClaim) -> tuple[int, tuple[str, ...]]:
            return (
                0 if any(item in named for item in claim.items) else 1,
                tuple(sorted(item.key for item in claim.items)),
            )

        return tuple(sorted((claim for claim in claims if claim.target == target), key=rank))

    def claim_mismatch(self, claim: MediaClaim, requested: frozenset[MediaItem]) -> str | None:
        del requested
        name = release_name(claim.reading)
        return None if name is None else self._books().mismatch(claim.target.key, name)

    def claim_refusal(
        self, claim: MediaClaim, requested: frozenset[MediaItem], today: date
    ) -> str | None:
        del requested, today
        name = release_name(claim.reading)
        return None if name is None else self._books().refusal(claim.target.key, name)

    def claim_preference(self, claim: MediaClaim) -> tuple[int, ...]:
        name = release_name(claim.reading)
        return () if name is None else self._books().preference(claim.target.key, name)

    def claim_pack(self, claim: MediaClaim) -> str | None:
        del claim
        return None

    def needs_release_nfo(
        self, claim: MediaClaim, requested: frozenset[MediaItem], refusal: str | None
    ) -> bool:
        del requested, refusal
        name = release_name(claim.reading)
        return False if name is None else self._books().needs_nfo(claim.target.key, name)

    def needs_discovery_nfo(self, claims: frozenset[MediaClaim]) -> bool:
        keys = [claim.target.key for claim in claims]
        name = next(
            (found for claim in claims if (found := release_name(claim.reading)) is not None),
            None,
        )
        return False if name is None else self._books().needs_discovery_nfo(keys, name)

    def apply_release_nfo(self, release: Release, nfo: ReleaseNfo) -> Release:
        """Fill missing or production-only audiobook metadata fields on ``release``."""

        if nfo.status != "ok":
            return release
        if (
            nfo.lead_narrator
            and not only_states_a_production(nfo.lead_narrator)
            and (not release.lead_narrator or only_states_a_production(release.lead_narrator))
        ):
            lead = nfo.lead_narrator
        else:
            lead = release.lead_narrator
        runtime = (
            release.runtime_minutes if release.runtime_minutes is not None else nfo.runtime_minutes
        )
        abridged = release.abridged if release.abridged is not None else nfo.abridged
        asin = release.asin or nfo.asin
        if (lead, runtime, abridged, asin) == (
            release.lead_narrator,
            release.runtime_minutes,
            release.abridged,
            release.asin,
        ):
            return release
        return replace(
            release,
            lead_narrator=lead,
            runtime_minutes=runtime,
            abridged=abridged,
            asin=asin,
        )

    def wanted_exclusions(self, target: LibraryTarget, today: date) -> WantedExclusions:
        record = self._state(target).record
        return WantedExclusions(
            unreleased=frozenset(
                edition.item.key
                for edition in record.editions
                if (released := edition_release_date(record, edition)) is not None
                and released > today
            )
        )

    def availability(
        self, target: LibraryTarget, metadata: MetadataResult | None, today: date
    ) -> Availability:
        """A book dated after ``today`` waits; there is no other stage to choose."""

        record = self._state(target).record
        released = edition_release_date(record, default_edition(record)) or (
            None if metadata is None else metadata.release_date
        )
        return Availability(
            "released",
            released is None or released <= today,
            ("released",),
            released is not None,
            released,
        )

    def search_query(self, items: tuple[MediaItem, ...]) -> str:
        record = self._items_state(items).record
        return _joined(*_search_parts(record))

    def search_queries(self, items: tuple[MediaItem, ...]) -> tuple[IndexerQuery, ...]:
        record = self._items_state(items).record
        author, title = _search_parts(record)
        query = IndexerQuery(
            _joined(author, title),
            self.feed_categories,
            title=record.title,
            author=record.authors[0] if record.authors else "",
            kind=SEARCH_KIND_AUDIOBOOK,
        )
        # Initials are listed apart (``George R R Martin``), unlike a title's.
        name = author.replace(".", " ")
        if not respelled(name) and not respelled(title):
            return (query,)
        text = _joined(clean_search_title(name), clean_search_title(title))
        return (query, replace(query, query=text, respelled=True))

    def import_layout(
        self, items: tuple[MediaItem, ...], file: FileFacts | None = None
    ) -> PurePosixPath:
        del file
        if len(items) != 1:
            raise ValueError("an audiobook import covers exactly one item")
        record = self._items_state(items).record
        return render_layout(self._naming, record)

    def unit_layout(
        self, items: tuple[MediaItem, ...], unit: ImportUnit, file: FileFacts | None = None
    ) -> ImportLayout:
        del file
        if len(items) != 1:
            raise ValueError("an audiobook import covers exactly one item")
        record = self._items_state(items).record
        return render_unit_layout(self._naming, record, unit)

    def runtime_minutes(
        self, items: tuple[MediaItem, ...], metadata: MetadataResult | None
    ) -> int | None:
        self._items_state(items)
        if metadata is None or not metadata.runtime_minutes:
            return None
        return metadata.runtime_minutes

    def cleanup_descriptors(self) -> tuple[CleanupDescriptor, ...]:
        """One item per book: its default recording, identified by that ASIN.

        A file of any other recording is no item here, so what a server says of
        the default one never answers for it.
        """

        descriptors: list[CleanupDescriptor] = []
        for state in self._states.values():
            default = default_edition(state.record)
            asin = normalize_asin(default.audible_asin)
            descriptors.append(
                CleanupDescriptor(
                    state.record.target,
                    narrated_title(state.record),
                    "audiobooks",
                    EXTERNAL_KIND,
                    () if asin is None else (MetadataIdentifier("asin", asin),),
                    (CleanupItem(default.item.key, ()),),
                    history_noun="listening",
                )
            )
        return tuple(descriptors)

    def presentations(self) -> tuple[TargetPresentation, ...]:
        return tuple(self._presentation(state.record) for state in self._states.values())

    def presentation(self, target: LibraryTarget) -> TargetPresentation:
        return self._presentation(self._state(target).record)

    @staticmethod
    def _presentation(record: AudiobookRecord) -> TargetPresentation:
        return TargetPresentation(
            record.target,
            PRESENTATION_KIND,
            record.title,
            sort_key(record.title),
            record.year,
            tuple(
                ItemPresentation(
                    edition.item,
                    record.title
                    if edition.is_default
                    else (edition.aliases[0] if edition.aliases else edition.item.key),
                    (index,),
                )
                for index, edition in enumerate(record.editions)
            ),
        )

    def request_parts(self, metadata: MetadataResult) -> tuple[ItemGroup, ...] | None:
        return None

    def request_part_items(
        self, metadata: MetadataResult, part_key: str
    ) -> tuple[RequestablePartItem, ...]:
        return ()

    def request_variant(self, metadata: MetadataResult) -> str | None:
        return None

    def requested_items(self, target: LibraryTarget, part: str | None) -> tuple[str, ...]:
        state = self._state(target)
        return () if part is not None else (state.default.key,)

    def request_refusal(
        self, target: LibraryTarget, metadata: MetadataResult, parts: Collection[str]
    ) -> str | None:
        """Refused where the ids are another recording's, which would be fetched instead."""

        record = self._state(target).record
        wanted = audible_identities(metadata)
        others: list[str] = []
        for edition in record.editions:
            asin = edition.audible_asin or (record.asin if edition.is_default else None)
            if not any(same_recording(one, edition.audible_region, asin) for one in wanted):
                continue
            if edition.is_default:
                return None
            others.append(edition.item.key)
        if others:
            return f"the ids are those of edition {', '.join(others)}, not of the default one"
        return None

    def lost_file_monitoring(
        self, target: LibraryTarget, item_keys: frozenset[str]
    ) -> MonitoringChange:
        editions = self._state(target).record.editions
        default = {edition.item.key for edition in editions if edition.is_default}
        return MonitoringChange(
            False if item_keys & default else None,
            {key: False for key in sorted(item_keys - default)},
        )

    def library_facts(
        self,
        target: LibraryTarget,
        metadata: MetadataResult | None,
        unmonitored: frozenset[str],
        today: date,
    ) -> TargetFacts:
        del unmonitored
        record = self._state(target).record
        origin = "" if metadata is None else metadata.publisher
        released = record.release_date or (None if metadata is None else metadata.release_date)
        runtime_minutes = default_edition(record).runtime_minutes or (
            None if metadata is None else metadata.runtime_minutes
        )
        return TargetFacts(
            origin,
            released if released is not None and released >= today else None,
            released if released is not None and released < today else None,
            author=record.author,
            narrator=record.narrator,
            runtime_minutes=runtime_minutes,
        )

    def _content(self, files: Iterable[Path]) -> list[Path]:
        """A transfer's audio files. A link is never followed: it could name any
        file this host can read."""

        return [
            path
            for path in files
            if path.suffix.lower() in self.content_suffixes and not path.is_symlink()
        ]

    def classify_transfer(
        self, files: Sequence[str], *, requested_items: int
    ) -> tuple[ImportUnit, ...]:
        if not files:
            # The client has not listed them yet.
            raise TransferNotVisible([])
        paths = self._content(map(Path, files))
        if not paths:
            return ()
        try:
            root = Path(os.path.commonpath([path.parent for path in paths]))
        except ValueError:
            root = paths[0].parent
        grouped = group_audio_paths(root, paths, split_m4b=requested_items > 1)
        if requested_items <= 1:
            m4b_files = [path for path in paths if path.suffix.lower() == ".m4b"]
            if len(m4b_files) > 1 or len(grouped) > 1:
                all_parts = tuple(
                    UnitPart(part.source, "primary", position=index)
                    for index, part in enumerate(
                        (part for group in grouped for part in group), start=1
                    )
                )
                reason = (
                    "transfer contains multiple .m4b audiobook files"
                    if len(m4b_files) > 1
                    else "transfer contains multiple audiobook folders"
                )
                return (
                    ImportUnit(
                        all_parts,
                        UnitCompleteness.AMBIGUOUS,
                        reason,
                        representative=all_parts[0].source,
                    ),
                )
        return tuple(
            ImportUnit(parts, UnitCompleteness.COMPLETE, representative=parts[0].source)
            for parts in grouped
        )

    def group_manual_files(self, root: Path, files: Sequence[Path]) -> tuple[ImportUnit, ...]:
        audio = [path for path in files if path.suffix.lower() in self.content_suffixes]
        return tuple(manual_units(root, audio))

    def order_unit_parts(self, unit: ImportUnit, facts: Mapping[Path, MediaFacts]) -> ImportUnit:
        """By disc and track when every file's can be told and no two agree,
        else as given. Partial tags would interleave discs."""

        if len(unit.parts) <= 1:
            return unit
        ordered = list(unit.parts)
        tags = [
            {} if (media := facts.get(part.source)) is None else dict(media.tags)
            for part in ordered
        ]
        discs = disc_numbers(
            [tag_int(stated, "disc") for stated in tags],
            [folder_disc(part.source) for part in ordered],
        )
        tracks = [track for stated in tags if (track := tag_int(stated, "track")) is not None]
        if discs is not None and len(tracks) == len(ordered):
            keys = list(zip(discs, tracks, strict=True))
            if len(set(keys)) == len(keys):
                ranked = sorted(zip(keys, ordered, strict=True), key=lambda pair: pair[0])
                ordered = [part for _key, part in ranked]
        renumbered = tuple(
            replace(part, position=index) for index, part in enumerate(ordered, start=1)
        )
        return replace(unit, parts=renumbered, representative=renumbered[0].source)

    def unmatched_title_reading(self, root: Path, unit: ImportUnit) -> TitleReading | None:
        source = unit.representative or (unit.parts[0].source if unit.parts else None)
        if source is None:
            return None
        rel = _relative_posix(root, source)
        title: str | None = None
        year: int | None = None
        # A chapter's own name is no book's, where a folder names the book.
        stem = "" if len(unit.parts) > 1 and len(rel.parts) > 1 else rel.stem
        for segment in (stem, *reversed(rel.parts[:-1]), root.name):
            if not segment or PART_FOLDER_RE.fullmatch(segment):
                continue
            cleaned, seg_year, _extras = clean_segment_title(segment)
            if year is None and seg_year is not None:
                year = seg_year
            if (
                title is None
                and cleaned
                and not GENERIC_TRACK_STEM_RE.fullmatch(cleaned)
                and any(char.isalpha() for char in cleaned)
            ):
                title = cleaned
            if title is not None and year is not None:
                break
        return None if title is None else TitleReading(title, year)

    def grade_manual_unit(
        self,
        unit: ImportUnit,
        reading: ReleaseReading | None,
        facts: Mapping[Path, MediaFacts],
    ) -> tuple[str, Revision]:
        del reading
        path = unit.representative or (unit.parts[0].source if unit.parts else Path())
        media = facts.get(path)
        if media is None:
            for part in unit.parts:
                if part.source in facts:
                    path = part.source
                    media = facts[part.source]
                    break
        return grade_audio_facts(media, path), Revision()

    def settle_units(
        self, items: tuple[MediaItem, ...], files: Sequence[Path], facts: Mapping[Path, MediaFacts]
    ) -> ImportUnit | None:
        audio = self._content(files)
        if not audio:
            return None
        root = Path(os.path.commonpath([path.parent for path in audio]))
        groups = self.group_manual_files(root, audio)
        runtime = self._edition(items).runtime_minutes
        return settle(root, groups, facts, runtime, self._titles(items))

    def length_known(self, items: tuple[MediaItem, ...]) -> bool:
        return bool(self._edition(items).runtime_minutes)

    def verify_unit(
        self,
        items: tuple[MediaItem, ...],
        unit: ImportUnit,
        facts: Mapping[Path, MediaFacts],
        release_quality: str | None,
        present: Sequence[MediaFacts | None] = (),
    ) -> UnitVerdict:
        record = self._items_state(items).record
        edition = self._edition(items)
        return verify(
            unit,
            facts,
            release_quality,
            runtime_minutes=edition.runtime_minutes,
            language=edition.language,
            abridged=edition_abridged(record, edition),
            titles=self._titles(items),
            own_asins=self._own_asins(items),
            in_library=self._books().has_asin,
            present=present,
        )

    def _edition(self, items: tuple[MediaItem, ...]) -> AudiobookEdition:
        editions = self._items_state(items).record.editions
        return next(edition for edition in editions if edition.item == items[0])

    def _titles(self, items: tuple[MediaItem, ...]) -> tuple[str, ...]:
        record = self._items_state(items).record
        return (record.title, *record.aliases, *self._edition(items).aliases)

    def _own_asins(self, items: tuple[MediaItem, ...]) -> frozenset[str]:
        record = self._items_state(items).record
        stated = (
            record.asin,
            *(edition.audible_asin for edition in record.editions if edition.item in items),
        )
        return frozenset(asin for value in stated if (asin := normalize_asin(value)))

    def valid_probe(self, facts: MediaFacts | None) -> str | None:
        if facts is not None and not facts.audio:
            return "file contains no audio stream"
        return None

    def contradiction(self, items: tuple[MediaItem, ...], facts: MediaFacts) -> str | None:
        stated = tag_asin(dict(facts.tags))
        if stated is None:
            return None
        known = self._own_asins(items)
        if not known or stated in known:
            return None
        return f"it is tagged as another recording (ASIN {stated})"

    def _items_state(self, items: tuple[MediaItem, ...]) -> AudiobookState:
        if not items:
            raise ValueError("at least one item is required")
        targets = {item.target for item in items}
        if len(targets) != 1:
            raise ValueError("items belong to more than one target")
        state = self._state(items[0].target)
        known = {edition.item for edition in state.record.editions}
        for item in items:
            if item not in known:
                raise LookupError("an item is not part of this audiobook")
        return state

    def _state(self, target: LibraryTarget) -> AudiobookState:
        if target.owner != self.owner:
            raise ValueError("target belongs to another module")
        try:
            return self._states[target.key]
        except KeyError as error:
            raise LookupError("this title is not in the library") from error

"""Pure in-memory movie-work and edition claim module."""

from __future__ import annotations

from collections.abc import Collection, Mapping
from dataclasses import dataclass, replace
from datetime import date, timedelta
from enum import StrEnum
from pathlib import PurePosixPath

from solarr_parser import (
    InterpretationShape,
    ParsedRelease,
    TitleContext,
    normalize_imdb_id,
    normalize_title,
)
from solarr_plugin_api import SEARCH_KIND_MOVIE, IndexerQuery, MetadataIdentifier, MetadataResult

from ._matching import (
    BindingIndex,
    interpretation_scope,
    view_names_target,
)
from ._naming import (
    CLEANING_FIELDS,
    FILE_TOKENS,
    MEDIA_3D,
    SAMPLE_MEDIA,
    FileFacts,
    NamingExample,
    NamingField,
    TokenRule,
    Value,
    check_fields,
    clean_title,
    clean_title_the,
    cleaning_of,
    file_values,
    media_3d_value,
    media_values,
    metadata_identifiers,
    quality_values,
    render_segment,
    resolve_values,
    text_value,
    title_first_character,
    title_the,
)
from ._search_text import respelled
from .availability import Availability
from .claims import LibraryTarget, MediaClaim, MediaItem, MonitoringChange, TargetEvaluation
from .cleanup import CleanupDescriptor, CleanupItem
from .content import VideoContentClassifier
from .presentation import ItemGroup, ItemPresentation, TargetFacts, TargetPresentation, sort_key
from .reader import DEFAULT_VIDEO_READER, ReleaseReader, ReleaseReading, video_detail
from .requesting import RequestablePartItem

#: What a reader calls one of these targets. A presentation word, not identity.
PRESENTATION_KIND = "movie"
#: What a media server calls one, as cleanup matches it.
EXTERNAL_KIND = "movie"


class MinimumAvailability(StrEnum):
    """The release stage a movie must reach before automatic acquisition grabs it.

    Upstream's ``MovieStatusType`` choices a reader can set (ADR-0060); its
    ``tba`` behaves as ``announced`` and is stored as that.
    """

    ANNOUNCED = "announced"
    IN_CINEMAS = "in_cinemas"
    RELEASED = "released"


#: Upstream's default for a new movie (``MovieResource``, the add form).
DEFAULT_MINIMUM_AVAILABILITY = MinimumAvailability.RELEASED

#: upstream's guess at a home release when no provider dated one.
_CINEMA_TO_RELEASE = timedelta(days=90)


def release_date(minimum: MinimumAvailability, metadata: MetadataResult | None) -> date | None:
    """The date a movie reaches ``minimum``: upstream's ``Movie.GetReleaseDate()``.

    ``announced`` takes the earliest known date. ``in_cinemas`` takes the cinema
    date when one is known. Otherwise, and for ``released``, the earlier of the
    physical and digital dates decides; with neither, the cinema date plus 90
    days; with no date at all there is none.
    """

    theatrical = None if metadata is None else metadata.theatrical_release
    home = tuple(
        value
        for value in (
            None if metadata is None else metadata.physical_release,
            None if metadata is None else metadata.digital_release,
        )
        if value is not None
    )
    if minimum is MinimumAvailability.ANNOUNCED:
        known = (*home, *(() if theatrical is None else (theatrical,)))
        return min(known) if known else None
    if minimum is MinimumAvailability.IN_CINEMAS and theatrical is not None:
        return theatrical
    if home:
        return min(home)
    return None if theatrical is None else theatrical + _CINEMA_TO_RELEASE


def movie_available(
    minimum: MinimumAvailability,
    metadata: MetadataResult | None,
    today: date,
    *,
    delay_days: int = 0,
) -> bool:
    """upstream's ``Movie.IsAvailable(delay)``, over day-precision dates.

    ``announced`` is available at once; every other stage waits for
    :func:`release_date`, and with no date at all the movie is never available
    automatically. The delay applies to a real date only, as upstream's
    sentinel dates skip it.
    """

    if minimum is MinimumAvailability.ANNOUNCED:
        return True
    stage = release_date(minimum, metadata)
    return stage is not None and today >= stage + timedelta(days=delay_days)


@dataclass(frozen=True, slots=True)
class MovieEdition:
    item: MediaItem
    aliases: tuple[str, ...] = ()
    is_default: bool = False


@dataclass(frozen=True, slots=True)
class MovieRecord:
    target: LibraryTarget
    title: str
    aliases: tuple[str, ...]
    year: int | None
    editions: tuple[MovieEdition, ...]
    tmdb_id: int | None = None
    imdb_id: str | None = None
    #: ``None`` states nothing: a new movie takes the default and a
    #: replacement keeps the stored choice (ADR-0060).
    minimum_availability: MinimumAvailability | None = None


@dataclass(frozen=True, slots=True)
class _MovieState:
    record: MovieRecord
    editions: dict[str, MediaItem]
    default: MediaItem | None
    imdb_id: str | None


class MovieModule(VideoContentClassifier):
    """Resolve unnumbered interpretations against in-memory movie records."""

    def __init__(
        self,
        owner: str,
        records: tuple[MovieRecord, ...],
        naming: Mapping[str, str] | None = None,
        *,
        index_titles: bool = True,
        reader: ReleaseReader = DEFAULT_VIDEO_READER,
    ) -> None:
        """``index_titles=False`` defers the title bindings to first matching use.

        Normalizing every title and alias was most of a library load and no
        list read uses them. Records read back from the store were
        validated when written, so deferring loses no check there; a module
        built from new records keeps the default and refuses a blank or
        ambiguous title here.
        """

        if not owner.strip():
            raise ValueError("module owner must be non-blank")
        self._owner = owner
        self._reader = reader
        # Configured naming (ADR-0050); absent means the defaults, which are
        # the names this module rendered before naming was configurable.
        self._naming = resolve_values(NAMING.fields, naming)
        self._states: dict[str, _MovieState] = {}
        for record in records:
            self._states[record.target.key] = self._build_state(record)
        self._title_bindings: dict[str, dict[str, int | None]] | None = None
        self._presentations: tuple[TargetPresentation, ...] | None = None
        self._index: BindingIndex | None = None
        if index_titles:
            self._bindings()

    @property
    def owner(self) -> str:
        return self._owner

    @property
    def reader(self) -> ReleaseReader:
        return self._reader

    @property
    def feed_categories(self) -> tuple[int, ...]:
        """The Newznab Movies family; a parent category includes its children."""

        return (2000,)

    @property
    def feed_kinds(self) -> tuple[str, ...]:
        return (SEARCH_KIND_MOVIE,)

    def possible_targets(
        self, release_value: str, neutral: tuple[ReleaseReading, ...]
    ) -> tuple[LibraryTarget, ...]:
        if self._index is None:
            # Built on first use: a module loaded for one acquisition never
            # resolves an unscoped release and need not index the library.
            bindings = self._bindings()
            self._index = BindingIndex(
                (state.record.target, bindings[key]) for key, state in self._states.items()
            )
        parsed = tuple(
            detail for reading in neutral if (detail := video_detail(reading)) is not None
        )
        return self._index.named(release_value, parsed)

    def _bindings(self) -> dict[str, dict[str, int | None]]:
        """Every target's normalized title bindings, by target key, built once."""

        if self._title_bindings is None:
            self._title_bindings = {
                key: _title_bindings(state.record) for key, state in self._states.items()
            }
        return self._title_bindings

    def targets(self) -> tuple[LibraryTarget, ...]:
        return tuple(state.record.target for state in self._states.values())

    def cleanup_descriptors(self) -> tuple[CleanupDescriptor, ...]:
        return tuple(
            CleanupDescriptor(
                state.record.target,
                state.record.title,
                "movies",
                EXTERNAL_KIND,
                tuple(
                    MetadataIdentifier(namespace, value)
                    for namespace, value in sorted(_record_identifiers(state.record).items())
                ),
                tuple(CleanupItem(edition.item.key, ()) for edition in state.record.editions),
            )
            for state in self._states.values()
        )

    def parser_context(self, target: LibraryTarget) -> TitleContext:
        record = self._state(target).record
        return TitleContext(
            record.title,
            aliases=record.aliases,
            preferred_shape=InterpretationShape.UNNUMBERED,
        )

    def presentations(self) -> tuple[TargetPresentation, ...]:
        # Built once: the records never change after construction, and every
        # whole-library read asks for all of them.
        if self._presentations is None:
            self._presentations = tuple(
                self._presentation(state.record) for state in self._states.values()
            )
        return self._presentations

    def presentation(self, target: LibraryTarget) -> TargetPresentation:
        return self._presentation(self._state(target).record)

    def _presentation(self, record: MovieRecord) -> TargetPresentation:
        """A movie reads as its title and year; its items are its editions.

        The default edition is named by the work rather than by its key, which
        is usually a placeholder like ``default`` that means nothing to a
        reader; a named edition is named by its first alias, which is the
        spelling the library was given.

        A movie states no item group. Its editions are alternative cuts of one
        work rather than a run divided into parts, so there is nothing to
        section: an invented single group would add a heading and a collapse
        control to a page that has one row under them.
        """

        return TargetPresentation(
            record.target,
            PRESENTATION_KIND,
            record.title,
            sort_key(record.title),
            record.year,
            tuple(
                ItemPresentation(
                    edition.item,
                    self._edition_label(record, edition),
                    (index,),
                )
                for index, edition in enumerate(record.editions)
            ),
        )

    @staticmethod
    def _edition_label(record: MovieRecord, edition: MovieEdition) -> str:
        if edition.is_default:
            return record.title
        return edition.aliases[0] if edition.aliases else edition.item.key

    def expand(self, target: LibraryTarget) -> tuple[MediaItem, ...]:
        return tuple(edition.item for edition in self._state(target).record.editions)

    def request_parts(self, metadata: MetadataResult) -> tuple[ItemGroup, ...] | None:
        return None

    def request_part_items(
        self, metadata: MetadataResult, part_key: str
    ) -> tuple[RequestablePartItem, ...]:
        return ()

    def request_variant(self, metadata: MetadataResult) -> str | None:
        return None

    def requested_items(self, target: LibraryTarget, part: str | None) -> tuple[str, ...]:
        default = self._default_key(target)
        return () if part is not None or default is None else (default,)

    def request_refusal(
        self, target: LibraryTarget, metadata: MetadataResult, parts: Collection[str]
    ) -> str | None:
        # A movie's editions carry no ids, only titles, so the ids of the
        # metadata can name the work and never another edition of it.
        if self._default_key(target) is None:
            return "the movie has no default edition"
        return None

    def lost_file_monitoring(
        self, target: LibraryTarget, item_keys: frozenset[str]
    ) -> MonitoringChange:
        """Upstream unmonitors the movie whose file left the disk.

        The default edition is that movie, as is a movie's only edition; an
        independently managed edition is its own item, so only it stops being
        monitored.
        """

        key = self._default_key(target)
        default = set() if key is None else {key}
        return MonitoringChange(
            False if item_keys & default else None,
            {key: False for key in sorted(item_keys - default)},
        )

    def _default_key(self, target: LibraryTarget) -> str | None:
        """The item that is the movie itself: its default edition, or its only one."""

        state = self._state(target)
        if state.default is not None:
            return state.default.key
        editions = state.record.editions
        return editions[0].item.key if len(editions) == 1 else None

    def library_facts(
        self,
        target: LibraryTarget,
        metadata: MetadataResult | None,
        unmonitored: frozenset[str],
        today: date,
    ) -> TargetFacts:
        """A movie's studio and its release, ahead of it or behind it.

        The release is the date of the movie's own minimum availability, as
        upstream's index ``releaseDate`` (``Movie.GetReleaseDate``) states it:
        watched for while it is today or later, the movie's latest release once
        it has passed.
        """

        minimum = self._state(target).record.minimum_availability or DEFAULT_MINIMUM_AVAILABILITY
        released = release_date(minimum, metadata)
        return TargetFacts(
            "" if metadata is None else metadata.studio,
            released if released is not None and released >= today else None,
            released if released is not None and released < today else None,
            runtime_minutes=None if metadata is None else metadata.runtime_minutes,
        )

    def availability(
        self, target: LibraryTarget, metadata: MetadataResult | None, today: date
    ) -> Availability:
        """The movie's minimum availability and whether it has reached it (ADR-0060)."""

        minimum = self._state(target).record.minimum_availability or DEFAULT_MINIMUM_AVAILABILITY
        return Availability(
            minimum.value,
            movie_available(minimum, metadata, today),
            tuple(stage.value for stage in MinimumAvailability),
            metadata is not None
            and any(
                value is not None
                for value in (
                    metadata.theatrical_release,
                    metadata.physical_release,
                    metadata.digital_release,
                )
            ),
            release_date(minimum, metadata),
        )

    def claims(
        self,
        evaluation: TargetEvaluation,
        interpretations: tuple[ReleaseReading, ...],
    ) -> frozenset[MediaClaim]:
        state = self._state(evaluation.target)
        record = state.record
        bindings = self._bindings()[record.target.key]
        pairs = tuple(
            (reading, detail)
            for reading in interpretations
            if (detail := video_detail(reading)) is not None
        )
        parsed_view = tuple(parsed for _, parsed in pairs)
        named = view_names_target(parsed_view, frozenset(bindings))
        claims: set[MediaClaim] = set()
        for reading, interpretation in pairs:
            identity, _ = interpretation_scope(
                evaluation,
                interpretation,
                bindings=bindings,
                target_is_named_in_view=named,
            )
            if not identity or interpretation.episodes is not None:
                continue
            if (
                record.year is not None
                and interpretation.year is not None
                and interpretation.year != record.year
            ):
                continue
            if (
                record.tmdb_id is not None
                and interpretation.tmdb_id is not None
                and interpretation.tmdb_id != record.tmdb_id
            ):
                continue
            if (
                state.imdb_id is not None
                and interpretation.imdb_id is not None
                and normalize_imdb_id(interpretation.imdb_id) != state.imdb_id
            ):
                continue
            item = self._movie_item(state, interpretation)
            if item is not None:
                claims.add(MediaClaim(record.target, reading, (item,)))
        return frozenset(claims)

    def select(
        self, target: LibraryTarget, claims: frozenset[MediaClaim]
    ) -> tuple[MediaClaim, ...]:
        """Best-first: a claim naming a declared edition outranks the default
        item's claim, then sorted item keys for determinism (ADR-0023)."""

        state = self._state(target)
        named = frozenset(state.editions.values())

        def rank(claim: MediaClaim) -> tuple[int, tuple[str, ...]]:
            return (
                0 if any(item in named for item in claim.items) else 1,
                tuple(sorted(item.key for item in claim.items)),
            )

        return tuple(sorted((claim for claim in claims if claim.target == target), key=rank))

    def search_query(self, items: tuple[MediaItem, ...]) -> str:
        return self._titled(self._items_state(items).record)

    def search_queries(self, items: tuple[MediaItem, ...]) -> tuple[IndexerQuery, ...]:
        record = self._items_state(items).record
        query = IndexerQuery(self._titled(record), self.feed_categories, kind=SEARCH_KIND_MOVIE)
        title = respelled(record.title)
        if not title:
            return (query,)
        text = self._titled(replace(record, title=title))
        return (query, replace(query, query=text, respelled=True))

    def import_layout(
        self, items: tuple[MediaItem, ...], file: FileFacts | None = None
    ) -> PurePosixPath:
        # Titles are canonical record data, never the release spelling; only
        # the file tokens describe the file (ADR-0050 Decision 9).
        if len(items) != 1:
            raise ValueError("a movie import covers exactly one item")
        state = self._items_state(items)
        record = state.record
        item = items[0]
        edition = next(edition for edition in record.editions if edition.item == item)
        folder = NAMING.folder_name(
            self._naming, record.title, record.year, _record_identifiers(record)
        )
        values = _movie_values(record.title, record.year, _record_identifiers(record))
        if item != state.default:
            values["Edition Key"] = text_value(item.key)
            values["Edition Tags"] = text_value(edition.aliases[0] if edition.aliases else item.key)
        values |= quality_values(file, "Proper") | file_values(file)
        # Upstream's movie application names no VVC codec, and alone has the 3D token.
        values |= media_values(file, names_vvc=False)
        values[MEDIA_3D] = media_3d_value(file)
        return PurePosixPath(folder) / render_segment(
            self._naming[MOVIE_FILE], values, cleaning_of(self._naming)
        )

    def runtime_minutes(
        self, items: tuple[MediaItem, ...], metadata: MetadataResult | None
    ) -> int | None:
        """The movie's runtime, or None when no provider stated one (ADR-0048).

        Every edition is judged against the work's one runtime; no default is
        invented for a movie without one.
        """

        self._items_state(items)
        if metadata is None or not metadata.runtime_minutes:
            return None
        return metadata.runtime_minutes

    @staticmethod
    def _titled(record: MovieRecord, *, parenthesized: bool = False) -> str:
        """``Title`` alone, or with its year — bare for search, bracketed for paths."""

        if record.year is None:
            return record.title
        year = f"({record.year})" if parenthesized else str(record.year)
        return f"{record.title} {year}"

    def _items_state(self, items: tuple[MediaItem, ...]) -> _MovieState:
        if not items:
            raise ValueError("at least one item is required")
        targets = {item.target for item in items}
        if len(targets) != 1:
            raise ValueError("items belong to more than one target")
        state = self._state(items[0].target)
        known = {edition.item for edition in state.record.editions}
        for item in items:
            if item not in known:
                raise LookupError("an item is not part of this movie")
        return state

    @staticmethod
    def _movie_item(state: _MovieState, interpretation: ParsedRelease) -> MediaItem | None:
        if interpretation.edition is None:
            return state.default
        item = state.editions.get(normalize_title(interpretation.edition))
        if item is None and not state.editions:
            # A work that expands to only its unlabelled default item is not
            # split by edition, so a REMASTERED or Director's Cut release is
            # simply this movie (ADR-0015 Decision 2). Strict edition routing
            # applies only once the library names editions.
            return state.default
        return item

    def _state(self, target: LibraryTarget) -> _MovieState:
        if target.owner != self.owner:
            raise ValueError("target belongs to another module")
        try:
            return self._states[target.key]
        except KeyError as error:
            raise LookupError("this title is not in the library") from error

    def _build_state(self, record: MovieRecord) -> _MovieState:
        if record.target.owner != self.owner:
            raise ValueError("movie record target belongs to another module")
        if record.target.key in self._states:
            raise ValueError(f"duplicate target key: {record.target.key!r}")
        if not record.title.strip():
            raise ValueError("movie title must be non-blank")
        if not record.editions:
            raise ValueError("movie target must expand to at least one item")

        item_keys: set[str] = set()
        edition_index: dict[str, MediaItem] = {}
        default: MediaItem | None = None
        for edition in record.editions:
            if edition.item.target != record.target:
                raise ValueError("movie edition item belongs to another target")
            if edition.item.key in item_keys:
                raise ValueError("duplicate movie item key")
            item_keys.add(edition.item.key)
            if edition.is_default:
                if default is not None:
                    raise ValueError("movie target has more than one default edition")
                default = edition.item
            elif not edition.aliases:
                raise ValueError("non-default movie edition must have a title binding")
            for alias in edition.aliases:
                key = normalize_title(alias)
                if not key:
                    raise ValueError("edition alias must be non-blank")
                if key in edition_index:
                    raise ValueError(f"ambiguous edition binding: {alias!r}")
                edition_index[key] = edition.item

        normalized_imdb: str | None = None
        if record.imdb_id is not None:
            normalized_imdb = normalize_imdb_id(record.imdb_id)
            if normalized_imdb is None:
                raise ValueError("movie IMDb id is invalid")

        return _MovieState(record, edition_index, default, normalized_imdb)


def _title_bindings(record: MovieRecord) -> dict[str, int | None]:
    bindings: dict[str, int | None] = {}
    for title in (record.title, *record.aliases):
        key = normalize_title(title)
        if not key:
            raise ValueError("movie title binding must be non-blank")
        if key in bindings:
            raise ValueError(f"ambiguous title binding: {title!r}")
        bindings[key] = None
    return bindings


# -- configurable naming (ADR-0050) ------------------------------------------

MOVIE_FOLDER = "movie_folder"
MOVIE_FILE = "movie_file"

_TITLE_TOKENS = (
    TokenRule("Movie Title"),
    TokenRule("Movie CleanTitle"),
    TokenRule("Movie TitleThe"),
    TokenRule("Movie CleanTitleThe"),
    TokenRule("Movie TitleFirstCharacter"),
)
_FOLDER_TOKENS = (
    *_TITLE_TOKENS,
    TokenRule("Release Year"),
    TokenRule("ImdbId"),
    TokenRule("TmdbId"),
)
_FILE_TOKENS = (
    *_FOLDER_TOKENS,
    TokenRule("Edition Tags"),
    TokenRule("Edition Key"),
    *FILE_TOKENS,
    TokenRule(MEDIA_3D),
)
_TITLE_KEYS = frozenset({"movietitle", "moviecleantitle", "movietitlethe", "moviecleantitlethe"})

#: The sample every example renders: unsafe punctuation, an accented letter
#: and an article, so a preview shows what sanitization and the title
#: transforms actually do.
_SAMPLE_TARGET = LibraryTarget("naming-sample", "movie")
_SAMPLE = MovieRecord(
    _SAMPLE_TARGET,
    "The Amélie Heist: Part 2?",
    (),
    2010,
    (
        MovieEdition(MediaItem(_SAMPLE_TARGET, "default"), is_default=True),
        MovieEdition(MediaItem(_SAMPLE_TARGET, "directors-cut"), ("Director's Cut",)),
    ),
    tmdb_id=12345,
    imdb_id="tt0123456",
)
_SAMPLE_SUFFIX = ".mkv"
#: The file every example is named for, so a preview shows the file tokens.
_SAMPLE_FILE = FileFacts(
    "Bluray-1080p",
    version=2,
    release_title="The.Amelie.Heist.Part.2.2010.PROPER.1080p.BluRay.x264-EVOLVE",
    release_group="EVOLVE",
    custom_formats=("HDR",),
    media=SAMPLE_MEDIA,
)


def _record_identifiers(record: MovieRecord) -> dict[str, str]:
    identifiers: dict[str, str] = {}
    if record.tmdb_id is not None:
        identifiers["tmdb"] = str(record.tmdb_id)
    if record.imdb_id is not None:
        identifiers["imdb"] = record.imdb_id
    return identifiers


def _movie_values(title: str, year: int | None, identifiers: Mapping[str, str]) -> dict[str, Value]:
    return {
        "Movie Title": text_value(title),
        "Movie CleanTitle": text_value(clean_title(title)),
        "Movie TitleThe": text_value(title_the(title)),
        "Movie CleanTitleThe": text_value(clean_title_the(title)),
        "Movie TitleFirstCharacter": text_value(title_first_character(title_the(title))),
        "Release Year": text_value(None if year is None else str(year)),
        "ImdbId": text_value(identifiers.get("imdb")),
        "TmdbId": text_value(identifiers.get("tmdb")),
    }


class MovieNaming:
    """The movie module's naming scheme: one folder and one file template.

    Tokens follow upstream's movie names and meanings where Solarr holds the data;
    ``{Edition Key}`` is Solarr's own, because an edition here is a managed
    item with a stable key, and naming by that key is what this module did
    before naming was configurable.
    """

    fields: tuple[NamingField, ...] = (
        NamingField(MOVIE_FOLDER, "folder", "{Movie Title}{ (Release Year)}", _FOLDER_TOKENS),
        NamingField(
            MOVIE_FILE,
            "file",
            "{Movie Title}{ (Release Year)}{ - Edition Key}",
            _FILE_TOKENS,
        ),
        *CLEANING_FIELDS,
    )

    def problems(self, values: Mapping[str, str]) -> dict[str, str]:
        used, problems = check_fields(self.fields, values)
        folder = used.get(MOVIE_FOLDER)
        if folder is not None and not _TITLE_KEYS & set(folder):
            problems[MOVIE_FOLDER] = "must contain the movie title"
        file = used.get(MOVIE_FILE)
        if file is not None and not (_TITLE_KEYS & set(file) and "releaseyear" in file):
            problems[MOVIE_FILE] = "must contain the movie title and release year"
        if problems:
            return problems
        # The grammar can be right and the name still empty: a template of
        # nothing but tokens that are blank for a title, say.
        try:
            self.folder_name(values, _SAMPLE.title, _SAMPLE.year, _record_identifiers(_SAMPLE))
        except ValueError as error:
            problems[MOVIE_FOLDER] = str(error)
        try:
            self.examples(values)
        except ValueError as error:
            problems.setdefault(MOVIE_FILE, str(error))
        return problems

    def examples(self, values: Mapping[str, str]) -> tuple[NamingExample, ...]:
        module = MovieModule(_SAMPLE_TARGET.owner, (_SAMPLE,), values)
        folder = self.folder_name(values, _SAMPLE.title, _SAMPLE.year, _record_identifiers(_SAMPLE))
        examples = [NamingExample("movie_folder", folder)]
        for key, edition in (
            ("movie", _SAMPLE.editions[0]),
            ("movie_edition", _SAMPLE.editions[1]),
        ):
            layout = module.import_layout((edition.item,), _SAMPLE_FILE)
            path = PurePosixPath(folder, *layout.parts[1:-1], layout.parts[-1] + _SAMPLE_SUFFIX)
            examples.append(NamingExample(key, str(path)))
        return tuple(examples)

    def metadata_folder(self, values: Mapping[str, str], metadata: MetadataResult) -> str:
        return self.folder_name(
            values, metadata.title, metadata.year, metadata_identifiers(metadata)
        )

    def folder_name(
        self,
        values: Mapping[str, str],
        title: str,
        year: int | None,
        identifiers: Mapping[str, str],
    ) -> str:
        return render_segment(
            values[MOVIE_FOLDER], _movie_values(title, year, identifiers), cleaning_of(values)
        )


NAMING = MovieNaming()

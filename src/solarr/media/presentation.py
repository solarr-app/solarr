"""How a media type presents its targets and items to a reader (PLAN §5, 3.2).

A read surface — the combined library, a target's detail page, the calendar —
needs words and an ordering that core does not own: only the TV module knows
that an item is ``S01E02`` and when it aired, and only the movie module knows
which edition is the unlabelled default. Core asks each module for a
presentation and then filters, sorts and pages the result without ever reading
a media kind, exactly as the claim seam does with items (ADR-0015).

``kind`` is a presentation word, not an identity: it is what a reader calls
this sort of target. Identity stays the opaque ``LibraryTarget``.

Grouping is the same shape of fact one level down: only the TV module knows
that its items fall into seasons, and only it knows which season each is in. A
module states the group on the item it presents, and core sorts and sections on
that group without ever learning what a season is.
"""

from __future__ import annotations

from collections.abc import Collection, Sequence
from dataclasses import dataclass
from datetime import date
from itertools import groupby
from typing import Protocol, runtime_checkable

from solarr_plugin_api import MetadataResult

from .claims import LibraryTarget, MediaItem

__all__ = [
    "DescribingModule",
    "ItemDescription",
    "ItemGroup",
    "ItemPresentation",
    "LibraryFactsModule",
    "PresentableModule",
    "TargetFacts",
    "TargetPresentation",
    "credits_for_role",
    "describe_items",
    "item_summary",
    "presented_items",
    "sort_key",
    "unreleased",
]


def sort_key(title: str) -> str:
    """A deterministic, locale-independent ordering key for one title.

    Case-folded and whitespace-collapsed, and nothing else. Collation is a
    reader's locale question that a paged server answer cannot ask: the host
    needs one stable order so that page 2 continues page 1, so it takes the
    order it can guarantee rather than an English-shaped one that would sort
    other languages worse than it sorts English.
    """

    return " ".join(title.casefold().split())


def credits_for_role(metadata: MetadataResult, role: str) -> tuple[str, ...]:
    """Return distinct non-blank credit names matching ``role``, preserving order."""

    folded = role.casefold()
    names = [credit.name.strip() for credit in metadata.credits if credit.role.casefold() == folded]
    return tuple(dict.fromkeys(name for name in names if name))


def unreleased(dated: date | None, dates_items: bool, today: date) -> bool:
    """Whether an item is not out yet, by the date its module places it on.

    A date carries no time of day, so an item dated today may not be out yet.
    An undated item is unreleased only where its target dates its items at
    all: there it is not yet announced, while a target that dates nothing (an
    imported catalog stored without dates) would otherwise want nothing.
    """

    return today <= dated if dated is not None else dates_items


@dataclass(frozen=True, slots=True)
class ItemGroup:
    """The section one item sits in, as the owning module divides its target.

    A module that has no division to state says nothing — a single-item target
    has no sections — and a reader then sees the target's items as one list.

    ``kind`` and ``number`` are the machine-readable half and ``label`` is the
    module's own words for the same fact. A client that knows the kind renders
    the number in its reader's language ("Season 3", "Saison 3"); one that has
    never seen the kind shows ``label`` rather than inventing a heading or
    hiding the section. That is the same contract the presentation ``kind``
    already has, so a plugin can introduce a division nobody has translated yet
    without its items disappearing from the page.
    """

    #: Stable within its target, and the only thing core matches groups on.
    key: str
    #: The module's own word for this sort of division, e.g. ``season``.
    kind: str
    #: The ordinal a reader names the group by, where the division has one.
    number: int | None
    #: The module's own words, for a client with no translation for ``kind``.
    label: str
    #: Module-owned ordering among its target's groups; core sorts on it blindly.
    order: int


@dataclass(frozen=True, slots=True)
class ItemPresentation:
    """One media item as its module would name, order and file it."""

    item: MediaItem
    label: str
    #: Module-owned ordering within its target; core sorts on it blindly.
    ordering: tuple[int, ...]
    #: The date the item is placed on, when the module knows one.
    dated: date | None = None
    #: The section this item belongs to, when its module divides its target.
    group: ItemGroup | None = None
    #: What the item is called beside its label, when the module knows.
    name: str | None = None


@dataclass(frozen=True, slots=True)
class TargetPresentation:
    """One library target as its module would name, order and expand it."""

    target: LibraryTarget
    kind: str
    title: str
    sort_title: str
    year: int | None
    items: tuple[ItemPresentation, ...]


@runtime_checkable
class PresentableModule(Protocol):
    """A media-type module that can describe its targets to a read surface.

    One invariant binds this protocol to :class:`~solarr.media.claims.MediaTypeModule`:
    a presentation's items are the same items, keyed the same way, as the
    module's ``expand`` of that target. Read surfaces count what a target still
    wants from the presentation — an item with no recorded file is wanted —
    while the acquisition loop sweeps ``expand``. A module that presented a
    different set would make the two disagree about the same target, and the
    disagreement would show as a count nobody can act on.
    """

    @property
    def owner(self) -> str: ...

    def presentations(self) -> tuple[TargetPresentation, ...]: ...

    def presentation(self, target: LibraryTarget) -> TargetPresentation: ...


def presented_items(module: object, target: LibraryTarget) -> tuple[ItemPresentation, ...]:
    """The target's items in the module's order; none when it presents none."""

    if not isinstance(module, PresentableModule):
        return ()
    try:
        items = module.presentation(target).items
    except LookupError:
        return ()
    return tuple(sorted(items, key=lambda entry: entry.ordering))


def describe_items(
    items: Sequence[ItemPresentation], keys: Collection[str], *, names: bool = True
) -> str:
    """Items as a sentence or one line of a list names them, never by key.

    One item carries its name, unless ``names`` is off. Several are named by
    label, with a whole section by its heading and three or more consecutive
    ones of a section by their first and last, so a season is not thirteen numbers.
    Keys the module no longer presents leave only a count.
    """

    wanted = set(keys)
    if not wanted:
        return ""
    ordered = sorted(items, key=lambda entry: entry.ordering)
    chosen = [entry for entry in ordered if entry.item.key in wanted]
    if len(chosen) != len(wanted):
        return f"{len(wanted)} item" + ("" if len(wanted) == 1 else "s")
    if len(chosen) == 1:
        only = chosen[0]
        return f"{only.label} · {only.name}" if names and only.name else only.label
    sections: dict[str | None, list[ItemPresentation]] = {}
    for entry in ordered:
        sections.setdefault(None if entry.group is None else entry.group.key, []).append(entry)
    # What to say, with where it stands: two neighbours in one run are
    # consecutive items of one section, or consecutive whole sections.
    said: list[tuple[str | None, int, str]] = []
    for position, (section, entries) in enumerate(sections.items()):
        group = entries[0].group
        if group is not None and len(entries) > 1 and all(e.item.key in wanted for e in entries):
            said.append(("", position, group.label))
            continue
        said.extend(
            (section, index, entry.label)
            for index, entry in enumerate(entries)
            if entry.item.key in wanted
        )
    parts: list[str] = []
    for (section, _), run in groupby(
        enumerate(said), key=lambda pair: (pair[1][0], pair[1][1] - pair[0])
    ):
        labels = [label for _, (_, _, label) in run]
        # Items in no section (a film's editions) are a set, not a run.
        whole = section is None or len(labels) < 3
        parts.extend(labels if whole else (f"{labels[0]}–{labels[-1]}",))
    return ", ".join(parts)


def item_summary(presentation: TargetPresentation, keys: Collection[str]) -> str:
    """What a row names beside its title; empty when the title already says it."""

    summary = describe_items(presentation.items, keys)
    return "" if summary.casefold() == presentation.title.casefold() else summary


@dataclass(frozen=True, slots=True)
class TargetFacts:
    """What a media type states about one target for the combined library.

    Each fact is one Library field whose meaning differs by media type, so core
    sorts and shows it without knowing which meaning it carries: a series is
    carried by a network, watched for its next airing and last aired on its
    previous one; a movie is made by a studio and watched for, then dated by,
    its release.
    """

    #: Who carries or makes the target; empty when no provider said.
    origin: str = ""
    #: The next date the target is watched for, today or later, when known.
    upcoming: date | None = None
    #: The latest date it already aired or released, before today, when known.
    latest: date | None = None
    #: Who wrote the work (audiobooks); empty when unsaid.
    author: str = ""
    #: Who reads the recording (audiobooks); empty when unsaid.
    narrator: str = ""
    #: Total duration in minutes when known.
    runtime_minutes: int | None = None


@runtime_checkable
class LibraryFactsModule(Protocol):
    """A media-type module that states its targets' library facts."""

    @property
    def owner(self) -> str: ...

    def library_facts(
        self,
        target: LibraryTarget,
        metadata: MetadataResult | None,
        unmonitored: frozenset[str],
        today: date,
    ) -> TargetFacts:
        """The target's facts on ``today``.

        ``metadata`` is the provider's recorded document without its episode
        catalog, or ``None`` where no provider answered; ``unmonitored`` names
        the items the host was told not to want.
        """
        ...


@dataclass(frozen=True, slots=True)
class ItemDescription:
    """What a provider tells of one held item beyond its name and date."""

    item_key: str
    overview: str = ""
    #: A wide still of the item, at its source; empty for none.
    image_url: str = ""


@runtime_checkable
class DescribingModule(Protocol):
    """A media-type module whose items a provider describes one by one."""

    def item_descriptions(
        self, target: LibraryTarget, metadata: MetadataResult
    ) -> tuple[ItemDescription, ...]:
        """The held items the metadata has something to tell of, in the title's order."""
        ...

"""Series and episode refresh merge helpers for library catalog refreshes (ADR-0056)."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import replace

from solarr.media import EpisodeRecord, LibraryTarget, MediaItem, TitleAlias, TvRecord
from solarr.media.tv import SPECIALS_SEASON, with_episodes
from solarr.storage.details import ItemMonitoring
from solarr_parser import normalize_title
from solarr_plugin_api import EpisodeMetadata, MetadataIdentifier, MetadataResult

from ._writes_identifiers import (
    item_key_from_external_ids,
    namespace_ids,
    numeric_id,
    series_title_aliases,
)


def lookup_identifiers(
    stored: Sequence[MetadataIdentifier], held: Sequence[tuple[str, int | str | None]]
) -> tuple[MetadataIdentifier, ...]:
    """The identifiers to look a title up by, in the module's preferred order.

    The record's own ids come first, in the order given; identifiers only the
    stored metadata knows follow. A title imported without metadata is looked
    up by the ids its record carries.
    """

    found: list[MetadataIdentifier] = []
    for namespace, value in held:
        if value is not None:
            found.append(MetadataIdentifier(namespace, str(value)))
    seen = {(identifier.namespace.casefold(), identifier.value) for identifier in found}
    for identifier in stored:
        if (identifier.namespace.casefold(), identifier.value) not in seen:
            found.append(identifier)
            seen.add((identifier.namespace.casefold(), identifier.value))
    if not found:
        raise ValueError("the title carries no external identifier to look it up by")
    return tuple(found)


def episode_record(target: LibraryTarget, value: EpisodeMetadata) -> EpisodeRecord:
    return EpisodeRecord(
        MediaItem(target, item_key_from_external_ids((value.identifier,))),
        value.season,
        value.number,
        (() if value.absolute_number is None else (value.absolute_number,)),
        air_date=value.air_date,
        title=value.title,
    )


def merge_series(
    record: TvRecord,
    result: MetadataResult,
    flags: Mapping[str, bool],
    monitor_new_items: bool,
    *,
    listed_specials: bool = True,
) -> tuple[TvRecord, tuple[ItemMonitoring, ...], int]:
    """The refreshed series, its new items' flags and how many items it kept unlisted.

    As upstream's ``RefreshEpisodeService``, every listed episode takes the
    provider's numbering and air date. It is matched to a held episode first by
    provider identity, across the whole listing, and only then by season and
    number among what is still unmatched (a series imported from upstream keys its
    episodes ``s01e01``); matching identity first keeps a renumbered episode's
    file with it whatever order the provider lists them in. Season and number
    mean the same episode only because the caller merges a listing numbered as
    the catalog is or agrees with it (``listing_refusal``). Unlike upstream, an
    episode the provider no longer lists is kept, with its file, flag and
    history, unless the provider's numbering now names another episode at its
    season and number.

    Absolute numbers must be unique within a season; provider data sometimes
    repeats them (the importer has met this), so the first listed keeps a
    number and later holders lose it. A provider that gives an episode no
    absolute number or air date leaves the held one in place: TVmaze gives no
    absolute numbers, and clearing them broke anime matching. A
    listing without specials (``listed_specials`` false) does not count the
    held specials as unlisted.

    A new episode's flag follows upstream: episode 0 of any season but the first
    is off (``GetMonitoredStatus``); otherwise its season's flag, which for a
    season already held is "any of its episodes is monitored" (how the compat
    season read answers it) and for a new season the series'
    ``monitorNewItems``, season 0 off (``RefreshSeriesService.UpdateSeasons``).
    """

    target = record.target
    listed = [(value, episode_record(target, value)) for value in result.episodes]
    by_key = {episode.item.key: episode for episode in record.episodes}
    matches: dict[int, EpisodeRecord] = {}
    matched: set[str] = set()
    for index, (_, fresh) in enumerate(listed):
        existing = by_key.get(fresh.item.key)
        if existing is not None and existing.item.key not in matched:
            matches[index] = existing
            matched.add(existing.item.key)
    by_number = {
        (episode.season, episode.number): episode
        for episode in record.episodes
        if episode.item.key not in matched
    }
    for index, (value, fresh) in enumerate(listed):
        if index in matches or fresh.item.key in by_key:
            continue
        existing = by_number.get((value.season, value.number))
        if existing is not None and existing.item.key not in matched:
            matches[index] = existing
            matched.add(existing.item.key)

    episodes: list[EpisodeRecord] = []
    new: list[EpisodeRecord] = []
    numbers: set[tuple[int, int]] = set()
    displaced: set[str] = set()
    for index, (_, fresh) in enumerate(listed):
        existing = matches.get(index)
        if (fresh.season, fresh.number) in numbers:
            # The provider listed one locator twice; the first listing takes
            # it. A held episode listed second keeps its old place below, like
            # an unlisted one, rather than losing its catalog entry.
            if existing is not None:
                displaced.add(existing.item.key)
            continue
        if existing is None:
            if fresh.item.key in by_key:
                continue  # its catalog entry already went to another listing
            episodes.append(fresh)
            new.append(fresh)
        else:
            episodes.append(
                replace(
                    existing,
                    season=fresh.season,
                    number=fresh.number,
                    absolute_numbers=fresh.absolute_numbers or existing.absolute_numbers,
                    air_date=fresh.air_date if fresh.air_date is not None else existing.air_date,
                    title=fresh.title or existing.title,
                )
            )
        numbers.add((fresh.season, fresh.number))
    retained = 0
    for episode in record.episodes:
        listed_elsewhere = episode.item.key in matched and episode.item.key not in displaced
        if listed_elsewhere or (episode.season, episode.number) in numbers:
            continue
        if listed_specials or episode.season != SPECIALS_SEASON:
            retained += 1
        episodes.append(episode)
    episodes = unique_absolutes(episodes)

    held_seasons: dict[int, bool] = {}
    for episode in record.episodes:
        monitored = flags.get(episode.item.key, True)
        held_seasons[episode.season] = held_seasons.get(episode.season, False) or monitored

    def season_monitored(season: int) -> bool:
        if season in held_seasons:
            return held_seasons[season]
        return season != 0 and monitor_new_items

    states = tuple(
        ItemMonitoring(
            target,
            episode.item.key,
            False
            if episode.number == 0 and episode.season != 1
            else season_monitored(episode.season),
        )
        for episode in new
    )
    identifiers = namespace_ids(result)
    updated = replace(
        with_episodes(record, tuple(episodes)),
        title=result.title,
        aliases=refreshed_aliases(record, result),
        tvdb_id=numeric_id(identifiers, "tvdb") or record.tvdb_id,
        tmdb_id=numeric_id(identifiers, "tmdb") or record.tmdb_id,
        imdb_id=identifiers.get("imdb") or record.imdb_id,
        # A provider that does not state a country leaves the held one.
        original_country=result.original_country or record.original_country,
        year=result.year if result.year is not None else record.year,
    )
    return updated, states, retained


def without_specials(result: MetadataResult) -> MetadataResult:
    return replace(
        result,
        episodes=tuple(episode for episode in result.episodes if episode.season != SPECIALS_SEASON),
    )


def unique_absolutes(episodes: Sequence[EpisodeRecord]) -> list[EpisodeRecord]:
    """Drop absolute numbers a season already gave an earlier episode."""

    seen: set[tuple[int, int]] = set()
    seen_special: set[tuple[int, float]] = set()
    unique: list[EpisodeRecord] = []
    for episode in episodes:
        absolutes = tuple(
            number for number in episode.absolute_numbers if (episode.season, number) not in seen
        )
        specials = tuple(
            number
            for number in episode.special_absolute_numbers
            if (episode.season, number) not in seen_special
        )
        seen.update((episode.season, number) for number in absolutes)
        seen_special.update((episode.season, number) for number in specials)
        unique.append(
            episode
            if absolutes == episode.absolute_numbers
            and specials == episode.special_absolute_numbers
            else replace(episode, absolute_numbers=absolutes, special_absolute_numbers=specials)
        )
    return unique


def refreshed_aliases(record: TvRecord, result: MetadataResult) -> tuple[TitleAlias, ...]:
    """Provider aliases first, then the old title and held aliases, one per binding.

    The module binds titles by their normalized form whatever the alias's
    season, so two spellings that normalize alike (a retitle that only drops a
    colon) are one binding: keeping both would make the record invalid and
    every later refresh fail.

    A provider's titles carry no season, so a held alias that names one
    (entered by a person or imported) keeps it when the provider lists the
    same title, and one held for several seasons keeps them all. A provider title or old title
    a person removed in the alias editor is not
    added back.
    """

    seen = {normalize_title(result.title)}
    removed = {normalize_title(alias.title) for alias in record.removed_aliases or ()}
    scoped: dict[str, list[TitleAlias]] = {}
    for alias in record.aliases:
        if alias.season is not None:
            scoped.setdefault(normalize_title(alias.title), []).append(alias)
    aliases: list[TitleAlias] = []
    # The old title stays an alias: releases already posted under it must
    # still match.
    offered = tuple(
        alias
        for alias in (*series_title_aliases(result), TitleAlias(record.title))
        if normalize_title(alias.title) not in removed
    )
    for alias in (*offered, *record.aliases):
        key = normalize_title(alias.title)
        if not key or key in seen:
            continue
        seen.add(key)
        aliases.extend(scoped.get(key, (alias,)))
    return tuple(aliases)

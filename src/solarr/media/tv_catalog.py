"""Which numbering a series' episode catalog uses, and whether a listing agrees.

A catalog refresh matches episodes by season and number, which is sound only
when the provider numbers them as the catalog does. Upstream never meets the
question: its catalog always comes from TVDB. Solarr asks whichever provider
answers, and TVmaze numbers some series (anime above all) differently from the
TVDB numbering an imported series carries. These pure functions let the TV
refresher accept a foreign listing only where its numbering demonstrably
agrees with the held episodes, and let the repair find what an earlier,
unchecked refresh added in another numbering.
"""

from __future__ import annotations

import base64
import json
import re
from datetime import timedelta
from typing import cast

from solarr_plugin_api import MetadataResult

from .tv import SPECIALS_SEASON, EpisodeRecord, TvRecord, with_episodes

__all__ = [
    "AGREEMENT",
    "DATE_TOLERANCE",
    "catalog_numbering",
    "foreign_listing",
    "item_key_namespaces",
    "listing_refusal",
    "refresh_duplicates",
]

#: Encoded by ``library_writes.item_key_from_external_ids``.
_ITEM_KEY_PREFIX = "item:v1:"
#: How the upstream TV importer (and the CLI) key an episode: upstream's season
#: and number, which upstream always takes from TVDB.
_LOCATOR_KEY = re.compile(r"s\d+e\d+")
_UPSTREAM_NUMBERING = "tvdb"

#: The share of held episodes a foreign listing must place at their season and
#: number (and, where both are dated, on the same day) to be trusted.
AGREEMENT = 0.9
#: Providers date an episode by their own time zone; a day either way agrees.
DATE_TOLERANCE = timedelta(days=1)


def item_key_namespaces(key: str) -> frozenset[str] | None:
    """The identifier namespaces a provider-derived item key encodes, or None.

    Any other key (an imported ``s01e02``, an edition key) answers None.
    """

    return frozenset(namespace for namespace, _ in _item_key_identifiers(key)) or None


def _imported(episode: EpisodeRecord) -> bool:
    return _LOCATOR_KEY.fullmatch(episode.item.key) is not None


def catalog_numbering(record: TvRecord) -> str | None:
    """The identifier namespace a series' episode catalog is numbered by.

    An imported catalog (``s01e02`` keys) carries upstream's numbering, TVDB's,
    whatever a refresh added beside it; a catalog built from a provider carries
    that provider's namespace in its keys. None when no key says. A catalog
    whose provider keys disagree with no imported key to settle it raises: it
    cannot be refreshed until it is repaired.
    """

    namespaces: set[str] = set()
    for episode in record.episodes:
        if _imported(episode):
            return _UPSTREAM_NUMBERING
        namespaces.update(item_key_namespaces(episode.item.key) or ())
    if len(namespaces) > 1:
        raise ValueError(
            f"the episode catalog mixes numberings ({', '.join(sorted(namespaces))}); "
            "repair it with `solarr catalog repair-duplicates` before refreshing"
        )
    return next(iter(namespaces), None)


def foreign_listing(record: TvRecord, result: MetadataResult) -> bool:
    """Whether the listing numbers episodes by another namespace than the catalog."""

    numbering = catalog_numbering(record)
    if numbering is None:
        return False
    return any(episode.identifier.namespace.casefold() != numbering for episode in result.episodes)


def listing_refusal(record: TvRecord, result: MetadataResult) -> str | None:
    """Why this listing must not be merged into the catalog, or None when it may.

    A listing in the catalog's own numbering is always accepted. A provider
    catalog in another numbering is refused. An imported catalog accepts a
    foreign listing only when its numbering demonstrably agrees, setting
    specials aside (each provider numbers them its own way, and a foreign
    listing's are not merged):

    - it places at least ``AGREEMENT`` of the held episodes at their season and
      number;
    - it places every season but the last held one exactly as held: the same
      episode numbers, no more and no fewer. A season listed one short or one
      long (a two-parter listed once, or twice) shifts every later number;
    - when it adds episodes, it places every held episode of the last held
      season, and every episode it adds lies after that season's last number
      or in a later season, not dated before the latest date it gives a held
      episode. A last season split in two leaves held episodes unplaced;
    - of the held episodes both sides date, at least ``AGREEMENT`` agree within
      ``DATE_TOLERANCE``. The upstream importer once kept no air
      dates, so for an imported catalog not yet refreshed this condition has
      nothing to compare, and the placement conditions above carry the check.
    """

    numbering = catalog_numbering(record)
    if not foreign_listing(record, result):
        return None
    other = sorted(
        {episode.identifier.namespace.casefold() for episode in result.episodes} - {numbering}
    )
    numbered = f"numbers episodes by {', '.join(other)}, but this series is numbered by {numbering}"
    if not any(_imported(episode) for episode in record.episodes):
        return numbered
    held = {
        (episode.season, episode.number): episode
        for episode in record.episodes
        if episode.season != SPECIALS_SEASON
    }
    listed = {
        (episode.season, episode.number): episode
        for episode in result.episodes
        if episode.season != SPECIALS_SEASON
    }
    covered = [locator for locator in held if locator in listed]
    if not held or len(covered) < AGREEMENT * len(held):
        return f"{numbered}, and places {len(covered)} of its {len(held)} episodes as it does"
    last_season = max(season for season, _ in held)
    for season in sorted({season for season, _ in held} - {last_season}):
        holds = {number for held_season, number in held if held_season == season}
        lists = {number for listed_season, number in listed if listed_season == season}
        if lists != holds:
            return (
                f"{numbered}, and lists {len(lists)} episodes in season {season}, "
                f"where the series holds {len(holds)}"
            )
    added = sorted(locator for locator in listed if locator not in held)
    if added:
        unplaced = sorted(
            locator for locator in held if locator[0] == last_season and locator not in listed
        )
        if unplaced:
            season, number = unplaced[0]
            return (
                f"{numbered}, and adds episodes but leaves out S{season:02}E{number:02} "
                "of the last held season"
            )
        last_number = max(number for season, number in held if season == last_season)
        latest = max(
            (value for locator in covered if (value := listed[locator].air_date) is not None),
            default=None,
        )
        for season, number in added:
            if season == last_season and number <= last_number:
                return f"{numbered}, and lists S{season:02}E{number:02} inside the held episodes"
            aired = listed[season, number].air_date
            if aired is not None and latest is not None and aired < latest:
                return (
                    f"{numbered}, and lists S{season:02}E{number:02} aired {aired.isoformat()}, "
                    f"before the held episodes' latest {latest.isoformat()}"
                )
    dated = [
        (held_date, listed_date)
        for locator in covered
        if (held_date := held[locator].air_date) is not None
        and (listed_date := listed[locator].air_date) is not None
    ]
    agreeing = sum(abs(a - b) <= DATE_TOLERANCE for a, b in dated)
    if agreeing < AGREEMENT * len(dated):
        return f"{numbered}, and dates {len(dated) - agreeing} of its episodes differently"
    return None


def refresh_duplicates(
    record: TvRecord, listing: MetadataResult | None
) -> tuple[tuple[EpisodeRecord, ...], str]:
    """Episodes an unchecked refresh added to an imported catalog in another numbering.

    ``listing`` is the series' stored provider listing, the one the last
    refresh merged. An episode keyed by another namespace than the catalog's
    stays only when that listing, judged by ``listing_refusal`` against the
    episodes in the catalog's own numbering, is accepted and adds the episode
    (same identifier, same season and number). Every other foreign-keyed
    episode is a duplicate: a special, one of a refused listing, or one no
    stored listing accounts for. Removing a genuinely new episode is undone by
    the next refresh from an agreeing listing. A provider catalog has no
    imported run to judge against and answers nothing.

    Answers the duplicates and how the listing was judged, for the report.
    """

    numbering = catalog_numbering(record)
    if numbering is None or not any(_imported(episode) for episode in record.episodes):
        return (), ""
    own: list[EpisodeRecord] = []
    foreign: list[EpisodeRecord] = []
    for episode in record.episodes:
        namespaces = item_key_namespaces(episode.item.key)
        if namespaces is not None and namespaces != frozenset({numbering}):
            foreign.append(episode)
        else:
            own.append(episode)
    if not foreign:
        return (), ""
    held = with_episodes(record, tuple(own))
    added: set[tuple[str, str, int, int]] = set()
    if listing is None or not foreign_listing(held, listing):
        basis = "no stored listing in another numbering accounts for them"
    elif (refusal := listing_refusal(held, listing)) is not None:
        basis = f"the stored listing {refusal}"
    else:
        basis = "the stored listing agrees"
        places = {(episode.season, episode.number) for episode in own}
        added = {
            (
                episode.identifier.namespace.casefold(),
                episode.identifier.value,
                episode.season,
                episode.number,
            )
            for episode in listing.episodes
            if episode.season != SPECIALS_SEASON and (episode.season, episode.number) not in places
        }
    duplicates = tuple(
        episode
        for episode in foreign
        if not any(
            (namespace, value, episode.season, episode.number) in added
            for namespace, value in _item_key_identifiers(episode.item.key)
        )
    )
    return duplicates, basis


def _item_key_identifiers(key: str) -> tuple[tuple[str, str], ...]:
    """The (namespace, value) pairs a provider-derived item key encodes."""

    if not key.startswith(_ITEM_KEY_PREFIX):
        return ()
    encoded = key.removeprefix(_ITEM_KEY_PREFIX)
    try:
        decoded: object = json.loads(base64.urlsafe_b64decode(encoded + "=" * (-len(encoded) % 4)))
    except ValueError:
        return ()
    if not isinstance(decoded, list):
        return ()
    pairs: list[tuple[str, str]] = []
    for pair in cast("list[object]", decoded):
        if isinstance(pair, list) and len(cast("list[object]", pair)) == 2:
            namespace, value = cast("list[object]", pair)
            if isinstance(namespace, str) and isinstance(value, str):
                pairs.append((namespace.casefold(), value))
    return tuple(pairs)

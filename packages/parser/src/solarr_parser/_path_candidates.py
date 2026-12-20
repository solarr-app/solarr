"""Path composition: the readings a containing folder justifies (ADR-0006).

String helpers for path-shaped input live in :mod:`._path`; this module
composes file and folder candidates through the named ADR-0006 rules.
"""

from __future__ import annotations

from dataclasses import replace

from ._assemble import RawFacts, assemble
from ._interpretations import parse_candidates
from ._markers import states_own_season
from ._path import (
    bare_number,
    leading_episode_number,
    mark_spaced_episode,
    remove_file_extension,
    split_path,
)
from ._rank import rank
from .types import Episodes, ParsedRelease, TitleContext


def _has_numbering(release: ParsedRelease | None) -> bool:
    """Whether a candidate states episode identity.

    A season-pack flag alone is context, not an answer.
    """
    if release is None or release.episodes is None:
        return False
    episodes = release.episodes
    return bool(episodes.numbers or episodes.absolute_numbers or episodes.air_date is not None)


def _folder_season(folder: ParsedRelease | None) -> int | None:
    """The season a folder names, when naming a season is all it does.

    ``Season 2`` and ``Season 2 - Total Series Action`` qualify. A folder that
    also carries episode numbers is a release folder, not a season folder.
    """
    if folder is None or folder.episodes is None:
        return None
    episodes = folder.episodes
    if not episodes.is_full_season or episodes.numbers or len(episodes.seasons) != 1:
        return None
    return episodes.seasons[0]


def _batch_member(folder: ParsedRelease | None, number: int | None) -> ParsedRelease | None:
    """Narrow an absolute-number batch folder to its bare-numbered file.

    Without folder context, ``921`` is read as compact S09E21. Inside a folder
    publishing absolute episodes 921–928, it means the one batch member 921.
    """
    if folder is None or folder.episodes is None or number is None:
        return None
    absolute = folder.episodes.absolute_numbers
    if len(absolute) < 2 or number not in absolute:
        return None
    return replace(folder, episodes=replace(folder.episodes, absolute_numbers=(number,)))


def _legacy_path_result(
    facts: RawFacts,
    stem: str,
    file_release: ParsedRelease | None,
    folder_release: ParsedRelease | None,
) -> ParsedRelease | None:
    """Reproduce ADR-0006's original first-match path resolution.

    Candidate collection may retain other justified readings, but this value
    is the compatibility primary: batch member, file-owned season,
    folder-supplied season, file numbering, folder numbering, then fallback.
    """
    batch = _batch_member(folder_release, bare_number(stem))
    if batch is not None:
        return batch
    if _has_numbering(file_release) and states_own_season(stem):
        return file_release
    season = _folder_season(folder_release)
    if season is not None:
        file_episodes = None if file_release is None else file_release.episodes
        numbers = () if file_episodes is None else file_episodes.numbers
        title = "" if not numbers else (file_release.title if file_release is not None else "")
        if not numbers:
            leading = leading_episode_number(stem)
            numbers = () if leading is None else (leading,)
        if numbers:
            return assemble(facts, title, Episodes(seasons=(season,), numbers=numbers))
    if _has_numbering(file_release):
        return file_release
    if _has_numbering(folder_release):
        return folder_release
    return file_release if file_release is not None else folder_release


def parse_path_candidates(
    path: str, context: TitleContext | None = None
) -> tuple[ParsedRelease, ...]:
    """Compose only path-context interpretations justified by ADR-0006.

    Filename and folder proposals remain separate. The function applies the
    named batch, file-owned-season and folder-supplied-season rules rather than
    concatenating text or exposing an unrestricted Cartesian product. The
    context-free ADR-0006 result remains the compatibility primary.
    """
    folder_name, name = split_path(path)
    if not name:
        return ()
    name = mark_spaced_episode(name)
    stem = remove_file_extension(name)
    file_candidates = parse_candidates(name, context)
    folder_candidates = parse_candidates(folder_name, context) if folder_name else ()

    # The compatibility primary is defined context-free. Without a context
    # the candidates above already are the neutral reading.
    if context is None:
        neutral_file, neutral_folder = file_candidates, folder_candidates
    else:
        neutral_file = parse_candidates(name)
        neutral_folder = parse_candidates(folder_name) if folder_name else ()
    facts = RawFacts(name)
    legacy = _legacy_path_result(
        facts,
        stem,
        neutral_file[0] if neutral_file else None,
        neutral_folder[0] if neutral_folder else None,
    )

    releases: set[ParsedRelease] = set()
    number = bare_number(stem)
    for folder in folder_candidates:
        batch = _batch_member(folder, number)
        if batch is not None:
            releases.add(batch)

    releases.update(
        release
        for release in file_candidates
        if _has_numbering(release) and states_own_season(stem)
    )

    for folder in folder_candidates:
        season = _folder_season(folder)
        if season is None:
            continue
        for file_release in file_candidates or (None,):
            file_episodes = None if file_release is None else file_release.episodes
            numbers = () if file_episodes is None else file_episodes.numbers
            title = "" if not numbers else (file_release.title if file_release is not None else "")
            if not numbers:
                leading = leading_episode_number(stem)
                numbers = () if leading is None else (leading,)
            if numbers:
                releases.add(assemble(facts, title, Episodes(seasons=(season,), numbers=numbers)))

    releases.update(release for release in file_candidates if _has_numbering(release))
    releases.update(release for release in folder_candidates if _has_numbering(release))
    releases.update(file_candidates)
    releases.update(folder_candidates)
    if legacy is not None:
        releases.add(legacy)
    return rank(releases, legacy, context)

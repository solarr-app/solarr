"""Native API response and request models for settings."""

from __future__ import annotations

from pydantic import BaseModel

from solarr.policy.season_packs import PackUpgradeMode


class SearchSweepResponse(BaseModel):
    """The periodic missing and cutoff search (ADR-0055).

    ``last_started`` is null before the first pass; ``last_finished`` is null
    while a pass runs. ``next_due`` is null while the sweep is off, and in the
    past when the next pass waits for the scheduler's next check.
    ``running`` is false on a host started without scheduled tasks, where no
    pass happens on its own.
    """

    enabled: bool
    interval_hours: int
    budget: int
    running: bool
    last_started: str | None
    last_finished: str | None
    last_summary: str
    next_due: str | None


class RssSyncResponse(BaseModel):
    """RSS sync of each indexer's recent releases (ADR-0057).

    ``last_started`` is null before the first pass; ``last_finished`` is null
    while a pass runs. ``next_due`` is null while RSS sync is off, and in the
    past when the next pass waits for the scheduler's next check.
    ``running`` is false on a host started without scheduled tasks.
    """

    enabled: bool
    interval_minutes: int
    running: bool
    last_started: str | None
    last_finished: str | None
    last_summary: str
    next_due: str | None


class StalledDownloadsResponse(BaseModel):
    """Stalled download handling (ADR-0064): off, a stall is only displayed."""

    enabled: bool
    timeout_minutes: int


class UnmonitorDeletedResponse(BaseModel):
    """Unmonitor deleted items (ADR-0078): off, as upstream's default.

    A refresh forgets the record of a file deleted outside Solarr either way;
    on, its item also stops being monitored, so it is not acquired again: the
    episode, as upstream's *Unmonitor Deleted Episodes*, or the movie, as
    *Unmonitor Deleted Movies*.
    """

    enabled: bool


class UpdateCheckSettingsResponse(BaseModel):
    """Whether the host may ask GitHub for newer releases (ADR-0087)."""

    enabled: bool


class SceneNumberingSettingsResponse(BaseModel):
    """Automatic per-episode scene numbering from TheXEM (ADR-0080): on by default."""

    enabled: bool


class CompletedDownloadsResponse(BaseModel):
    """Completed download handling (ADR-0071): off, imported transfers stay in the client.

    On, each imported transfer is removed with its data once its client is
    finished with it, as upstream's *Remove Completed*.
    """

    remove: bool


class ExtraFilesResponse(BaseModel):
    """Whether an import brings subtitle files along (ADR-0069); off by default."""

    import_extra_files: bool
    #: Comma separated, as saved: ``srt, ass``.
    extensions: str


class SeasonPacksResponse(BaseModel):
    """How much of a season pack must be new or better for an automatic grab (ADR-0085)."""

    #: ``all`` by default, ``threshold`` for a share of the episodes, or ``any``.
    upgrade: PackUpgradeMode
    #: Percent of the pack's episodes, read only by ``threshold``.
    threshold: int


class MediaAnalysisResponse(BaseModel):
    """*Analyse video files* (ADR-0070); on by default, as upstream."""

    enabled: bool
    #: The ffprobe the host runs; null when none was found.
    ffprobe: str | None

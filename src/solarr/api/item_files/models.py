"""Native API response and request models for item files."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel

from solarr.api.shared import RevisionResponse


class ItemFilePartResponse(BaseModel):
    """One file of an item (ADR-0091)."""

    path: str
    #: A supplemental part is a companion of the item, not its content.
    role: Literal["primary", "supplemental"]
    size: int | None
    position: int
    #: Not at its path when last looked for.
    missing: bool


class ItemFileResponse(BaseModel):
    """The file recorded for one item, as the host filed it."""

    target: str
    item: str
    path: str
    quality: str
    revision: RevisionResponse
    size: int | None
    #: The score this file was imported under, not a live measurement.
    format_score: int
    release_title: str
    acquisition: str | None
    #: Every file of the item, in order; ``path`` is the first primary one and
    #: ``size`` their total.
    parts: list[ItemFilePartResponse]
    #: Some of the item's primary files are missing.
    incomplete: bool


class PartRemovalOutcomeResponse(BaseModel):
    """What happened to one file of an item."""

    path: str
    status: Literal["preserved", "deleted", "already_missing", "failed"]
    error: str | None


class FileRemovalOutcomeResponse(BaseModel):
    """What happened to one managed file and its durable record."""

    item: str
    path: str
    removed: bool
    record_removed: bool
    status: Literal["preserved", "deleted", "already_missing", "failed"]
    error: str | None = None
    #: Each of the item's files; ``status`` and ``error`` sum them up.
    parts: list[PartRemovalOutcomeResponse]


class RemovedItemFileResponse(FileRemovalOutcomeResponse):
    """One requested item-file removal outcome."""

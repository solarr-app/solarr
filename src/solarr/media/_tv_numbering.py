"""How a series is numbered: the reader's choice and the shape it is stored as."""

from __future__ import annotations

from collections.abc import Mapping
from enum import StrEnum

from solarr_parser import InterpretationShape
from solarr_plugin_api import MetadataResult

from .tv_anime import looks_like_anime


class SeriesNumbering(StrEnum):
    """The three series types upstream has, in the order its form lists them (ADR-0098)."""

    STANDARD = "standard"
    DAILY = "daily"
    ANIME = "anime"


#: Standard is no preference, as an import from an existing setup stores it.
_SHAPES: Mapping[SeriesNumbering, InterpretationShape] = {
    SeriesNumbering.DAILY: InterpretationShape.DATED_EPISODE,
    SeriesNumbering.ANIME: InterpretationShape.ABSOLUTE_EPISODE,
}
_NUMBERINGS = {shape: numbering for numbering, shape in _SHAPES.items()}


def shape_of(numbering: SeriesNumbering) -> InterpretationShape | None:
    return _SHAPES.get(numbering)


def numbering_of(shape: InterpretationShape | None) -> SeriesNumbering:
    """What a stored shape is to a reader; every other shape is standard."""

    if shape is None:
        return SeriesNumbering.STANDARD
    return _NUMBERINGS.get(shape, SeriesNumbering.STANDARD)


def suggested_numbering(metadata: MetadataResult) -> SeriesNumbering | None:
    """The numbering metadata speaks for, or None where it says nothing about it."""

    return SeriesNumbering.ANIME if looks_like_anime(metadata) else None

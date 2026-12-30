"""Wire models and payload helpers shared across native API subjects."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date

from pydantic import BaseModel

from solarr.library.readmodel import Page
from solarr.media import TargetPresentation


class PageEnvelope[TRow](BaseModel):
    """The one paging envelope every paged native read answers with.

    The totals are the host's own, so a client never has to infer how much it
    is paging through from the length of the page it happens to be holding.
    """

    items: list[TRow]
    page: int
    page_size: int
    pages: int
    total: int


class RevisionResponse(BaseModel):
    """PROPER/REPACK/REAL standing of one file or release."""

    version: int
    real: int
    is_repack: bool


class RemovedResponse(BaseModel):
    """One configuration record this request removed."""

    key: str
    removed: bool


def _labels(named: TargetPresentation | None, keys: Sequence[str]) -> list[str]:
    labels = {} if named is None else {item.item.key: item.label for item in named.items}
    return [labels[key] for key in keys if key in labels]


def _date_text(value: date | None) -> str | None:
    return value.isoformat() if value is not None else None


def page_payload[T](page: Page[T], items: list[dict[str, object]]) -> dict[str, object]:
    """The one paging envelope every paged native read answers with."""

    return {
        "items": items,
        "page": page.page,
        "page_size": page.page_size,
        "pages": page.pages,
        "total": page.total,
    }

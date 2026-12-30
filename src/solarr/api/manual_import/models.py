"""Native API response and request models for manual import."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel


class ItemGroupResponse(BaseModel):
    """The section one item sits in, as its media type divides the target.

    Null on the item where the media type states no division. ``kind`` and
    ``number`` are the machine-readable half and ``label`` is the host's own
    words for the same fact, so a client renders a division it knows in its
    reader's language and shows the host's heading for one it has never seen.
    """

    key: str
    kind: str
    number: int | None
    label: str
    order: int


class ManualImportCandidateResponse(BaseModel):
    """One library target's preferred reading of a scanned file (ADR-0047)."""

    target: str
    owner: str
    key: str
    kind: str
    title: str
    year: int | None
    item_keys: list[str]
    item_labels: list[str]
    #: The items as a row names them: one by label and name, several shortened
    #: to sections and ranges; empty when the title already says it.
    item_summary: str
    #: The section every one of the items sits in; null when there is not one.
    group: ItemGroupResponse | None


class ManualImportReadingResponse(BaseModel):
    """The title a file's name or folder states, in the library or not."""

    title: str
    year: int | None


class ManualImportPreviewResponse(BaseModel):
    """What importing one unit as the stated items would do; nothing is written.

    ``ready`` imports, ``already_imported`` is a no-op the host recognized, and
    ``blocked`` carries the reason the import would be refused. ``warning`` is
    non-empty when a download for these items is still in progress: it imports
    over this file later only if it is an upgrade of it.
    """

    path: str
    target: str | None
    item_keys: list[str]
    status: Literal["ready", "already_imported", "blocked"]
    destination: str | None
    quality: str | None
    reason: str
    warning: str = ""
    #: Every file's destination for an item of several; empty for one file.
    destinations: list[str]


class ManualImportPartResponse(BaseModel):
    """One file of an item of several, at the position it is imported at."""

    path: str
    size: int
    position: int


class ManualImportFileResponse(BaseModel):
    """One importable unit below the scanned folder, with its reading.

    A unit is one file, or the files of one item: ``path`` is then the first,
    ``size`` their total and ``parts`` lists them. ``reason`` says why a person
    must look, when the files say so.
    """

    path: str
    size: int
    match: Literal["matched", "ambiguous", "unmatched"]
    candidates: list[ManualImportCandidateResponse]
    #: The single match's preview; null when a person must choose.
    proposal: ManualImportPreviewResponse | None
    #: What an unmatched file says it is; null when it states no title.
    reading: ManualImportReadingResponse | None
    #: Empty for one file.
    parts: list[ManualImportPartResponse]
    reason: str


class ManualImportScanResponse(BaseModel):
    folder: str
    files: list[ManualImportFileResponse]
    #: More files or folders exist than the bounded scan reports.
    truncated: bool


class ManualImportResultResponse(BaseModel):
    """One reviewed file's import outcome."""

    path: str
    target: str
    item_keys: list[str]
    status: Literal["imported", "already_imported", "failed"]
    destination: str | None
    message: str
    #: As a preview's.
    destinations: list[str]


class ManualImportRunResponse(BaseModel):
    imported: int
    already_imported: int
    failed: int
    results: list[ManualImportResultResponse]

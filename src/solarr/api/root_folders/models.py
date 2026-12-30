"""Native API response and request models for root folders."""

from __future__ import annotations

from pydantic import BaseModel


class RootFolderResponse(BaseModel):
    """One directory library content sits under.

    The path is the folder's key; ``name`` is an optional label, null when the
    folder has none, so a client shows the path alone.
    """

    id: int | None
    path: str
    name: str | None


class DirectoryEntryResponse(BaseModel):
    """One server-visible directory immediately below the listed path."""

    name: str
    path: str


class DirectoryListingResponse(BaseModel):
    """A bounded read-only view used by the root-folder path chooser."""

    path: str
    parent: str | None
    directories: list[DirectoryEntryResponse]
    writable: bool
    truncated: bool

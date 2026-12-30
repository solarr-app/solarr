"""Native JSON payload projections for root folders."""

from __future__ import annotations

from solarr.storage.folders import RootFolder


def root_folder_payload(folder: RootFolder) -> dict[str, object]:
    return {"id": folder.id, "path": folder.path, "name": folder.name}

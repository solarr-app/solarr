"""Native JSON payload projections for item files."""

from __future__ import annotations

from dataclasses import asdict

from solarr.files.records import ItemFile


def item_file_payload(item_file: ItemFile) -> dict[str, object]:
    return {
        "target": f"{item_file.target.owner}/{item_file.target.key}",
        "item": item_file.item_key,
        "path": item_file.path,
        "quality": item_file.quality,
        "revision": {
            "version": item_file.revision.version,
            "real": item_file.revision.real,
            "is_repack": item_file.revision.is_repack,
        },
        "size": item_file.size,
        # The score this file was imported under, not a live measurement.
        "format_score": item_file.format_score,
        "release_title": item_file.release_title,
        "acquisition": item_file.acquisition_id,
        "parts": [asdict(part) for part in item_file.all_parts],
        "incomplete": item_file.incomplete,
    }

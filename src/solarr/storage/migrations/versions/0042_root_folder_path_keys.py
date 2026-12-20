"""Address root folders by their path; keep the old key as an optional name.

A root folder used to carry a user-chosen ``folder_key`` that the web UI
presented as its "Name", although it was an immutable identity every stored
reference pointed at. People care about the directory, so the path becomes the
key and a new nullable ``name`` column holds a label that can change without
moving anything.

``folder_key`` stays because ``target_details.root_folder_key`` is a foreign key
onto it; from here on it always equals ``path``. Every existing folder keeps
its old key as its name, since that key was a label someone chose. The rewrite
moves every stored reference to a folder key in the same transaction:

- ``target_details.root_folder_key`` (the foreign key; it has no ``ON UPDATE
  CASCADE``, and the migration connection does not enable foreign-key
  enforcement, so ``defer_foreign_keys`` only matters to a caller that does),
- ``file_organization_operations.root_key``, a manifest's frozen root, and
  its frozen ``root_path`` when that path was normalized,
- ``compat_resource_ids.native_key`` for both ``rootfolder`` projections, so
  the integers Sonarr and Radarr clients hold keep naming the same folder,
- ``import_mappings.native_key`` for ``root-folder`` rows, so a re-import
  reconciles onto the folder it created.

Each key moves through a temporary spelling first: an old key may equal
another folder's path, and the unique constraints on ``root_folders`` and
``compat_resource_ids`` check row by row. A stored path is normalized the way
the store now normalizes a new one (surrounding whitespace and trailing ``/``
dropped) unless that spelling is already another folder's, in which case it is
kept as stored. Updating ``target_details`` advances its catalog generation
trigger, which is what a changed fact should do.

The downgrade drops ``name``. Keys stay paths, which are valid keys to the
earlier schema.

Revision ID: 0042_root_folder_path_keys
Revises: 0041_host_fact_generations
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0042_root_folder_path_keys"
down_revision: str | None = "0041_host_fact_generations"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TEMPORARY = "\x00ux-48\x00"

#: Every stored reference to a root folder key: (table, column, extra filter).
_REFERENCES: tuple[tuple[str, str, str], ...] = (
    ("root_folders", "folder_key", ""),
    ("target_details", "root_folder_key", ""),
    ("file_organization_operations", "root_key", ""),
    (
        "compat_resource_ids",
        "native_key",
        " AND resource = 'rootfolder' AND surface IN ('sonarr', 'radarr')",
    ),
    ("import_mappings", "native_key", " AND source_kind = 'root-folder'"),
)


def _normalized(path: str) -> str:
    stripped = path.strip()
    return (stripped.rstrip("/") or "/") if stripped else path


def upgrade() -> None:
    op.add_column("root_folders", sa.Column("name", sa.String(), nullable=True))
    bind = op.get_bind()
    bind.exec_driver_sql("PRAGMA defer_foreign_keys = ON")
    bind.exec_driver_sql("UPDATE root_folders SET name = folder_key")

    rows = bind.execute(sa.text("SELECT id, folder_key, path FROM root_folders ORDER BY id")).all()
    taken = {path for _, _, path in rows}
    paths: dict[int, str] = {}
    for folder_id, _, path in rows:
        candidate = _normalized(path)
        if candidate != path and candidate not in taken:
            taken.add(candidate)
            paths[folder_id] = candidate
        else:
            paths[folder_id] = path
    for folder_id, path in paths.items():
        bind.execute(
            sa.text("UPDATE root_folders SET path = :path WHERE id = :id"),
            {"path": path, "id": folder_id},
        )

    moves = {key: paths[folder_id] for folder_id, key, _ in rows if key != paths[folder_id]}
    for table, column, scope in _REFERENCES:
        for old in moves:
            bind.execute(
                sa.text(f"UPDATE {table} SET {column} = :temporary WHERE {column} = :old{scope}"),
                {"temporary": _TEMPORARY + old, "old": old},
            )
        for old, new in moves.items():
            bind.execute(
                sa.text(f"UPDATE {table} SET {column} = :new WHERE {column} = :temporary{scope}"),
                {"new": new, "temporary": _TEMPORARY + old},
            )

    # A manifest froze its root's path beside its key, and recovery compares
    # that against the folder's stored path, so a normalized path moves too.
    for folder_id, _, path in rows:
        if paths[folder_id] != path:
            bind.execute(
                sa.text(
                    "UPDATE file_organization_operations SET root_path = :new"
                    " WHERE root_key = :new AND root_path = :old"
                ),
                {"new": paths[folder_id], "old": path},
            )


def downgrade() -> None:
    with op.batch_alter_table("root_folders") as batch:
        batch.drop_column("name")

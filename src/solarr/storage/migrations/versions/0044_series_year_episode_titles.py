"""Keep each series' year and its episodes' titles for naming.

File names can now carry ``{Series TitleYear}`` and ``{Episode Title}``
(ADR-0050 Decision 9), which need facts the catalog tables never kept. Both
come from the stored metadata document, so existing series are backfilled
from it: the year as stated, each episode's title by season and number (item
keys of an imported series need not derive from the metadata identifiers). A
series without a stored document learns them on its next refresh.

The columns are added with ``ALTER TABLE ADD COLUMN``, not a table rebuild,
so the catalog-generation triggers (0038) stay in place.

Revision ID: 0044_series_year_episode_titles
Revises: 0043_indexer_categories
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from typing import Any, cast

import sqlalchemy as sa
from alembic import op

revision: str = "0044_series_year_episode_titles"
down_revision: str | None = "0043_indexer_categories"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _document(result_json: str) -> Mapping[str, Any]:
    try:
        decoded: object = json.loads(result_json)
    except ValueError:
        return {}
    return cast(Mapping[str, Any], decoded) if isinstance(decoded, Mapping) else {}


def upgrade() -> None:
    op.add_column("tv_targets", sa.Column("year", sa.Integer(), nullable=True))
    op.add_column("tv_episodes", sa.Column("title", sa.String(), nullable=True))

    connection = op.get_bind()
    rows = connection.execute(
        sa.text(
            "SELECT t.id, m.result_json FROM library_targets t "
            "JOIN tv_targets tv ON tv.target_id = t.id "
            "JOIN target_metadata m ON m.owner = t.owner AND m.target_key = t.target_key"
        )
    ).all()
    for target_id, result_json in rows:
        document = _document(result_json)
        year = document.get("year")
        if isinstance(year, int) and not isinstance(year, bool):
            connection.execute(
                sa.text("UPDATE tv_targets SET year = :year WHERE target_id = :id"),
                {"year": year, "id": target_id},
            )
        titles: dict[tuple[int, int], str] = {}
        episodes = document.get("episodes")
        for episode in cast("list[object]", episodes if isinstance(episodes, list) else []):
            if not isinstance(episode, Mapping):
                continue
            value = cast(Mapping[str, Any], episode)
            season, number, title = value.get("season"), value.get("number"), value.get("title")
            if isinstance(season, int) and isinstance(number, int) and isinstance(title, str):
                titles.setdefault((season, number), title)
        for (season, number), title in titles.items():
            connection.execute(
                sa.text(
                    "UPDATE tv_episodes SET title = :title WHERE season = :season "
                    "AND number = :number AND item_id IN "
                    "(SELECT id FROM media_items WHERE target_id = :id)"
                ),
                {"title": title, "season": season, "number": number, "id": target_id},
            )


def downgrade() -> None:
    # Native DROP COLUMN, for the same reason: a batch rebuild drops triggers.
    op.execute("ALTER TABLE tv_episodes DROP COLUMN title")
    op.execute("ALTER TABLE tv_targets DROP COLUMN year")

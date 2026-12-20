"""Durable per-surface quality size limits (ADR-0028 Decision 3, enforced by ADR-0048).

Only what has been written is stored. A quality with no row here has never been
configured, and the surface answers the generated asset's captured default for
it, so an untouched host answers exactly what upstream answers and a configured
one answers what it was told — with nothing in between that could be mistaken
for a default that was set on purpose.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from sqlalchemy import Engine, delete, select

from solarr.transaction import store_session

from .schema import CompatQualitySizeRow

__all__ = ["QualitySize", "QualitySizeStore"]


@dataclass(frozen=True, slots=True)
class QualitySize:
    """One surface's size limits for one upstream quality, in MB per minute.

    ``maximum`` and ``preferred`` are optional because upstream's own answer
    omits them for a quality with no limit; ``None`` is that absence, not a zero
    limit that would refuse everything.
    """

    surface: str
    quality_id: int
    minimum: float
    maximum: float | None = None
    preferred: float | None = None

    def __post_init__(self) -> None:
        if self.minimum < 0:
            raise ValueError(f"size minimum must not be negative: {self.minimum}")
        if self.maximum is not None and self.maximum < self.minimum:
            raise ValueError(
                f"size maximum {self.maximum} must not be below the minimum {self.minimum}"
            )
        if self.preferred is not None and self.preferred < self.minimum:
            raise ValueError(
                f"size preference {self.preferred} must not be below the minimum {self.minimum}"
            )


class QualitySizeStore:
    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def list(self, surface: str) -> tuple[QualitySize, ...]:
        """Every configured limit of one surface, in upstream quality id order."""

        with store_session(self._engine) as session:
            rows = session.scalars(
                select(CompatQualitySizeRow)
                .where(CompatQualitySizeRow.surface == surface)
                .order_by(CompatQualitySizeRow.quality_id)
            ).all()
            return tuple(
                QualitySize(
                    row.surface, row.quality_id, row.min_size, row.max_size, row.preferred_size
                )
                for row in rows
            )

    def replace(self, sizes: Sequence[QualitySize]) -> tuple[QualitySize, ...]:
        """Store these limits, leaving every quality they do not name alone.

        Upstream's own write is a partial one — Recyclarr submits the rows its
        configuration mentions and nothing else — so this is an upsert per named
        quality rather than a replacement of the surface's whole table. A row
        that is not named keeps whatever it had, including having nothing.
        """

        with store_session(self._engine) as session, session.begin():
            for size in sizes:
                row = session.scalar(
                    select(CompatQualitySizeRow).where(
                        CompatQualitySizeRow.surface == size.surface,
                        CompatQualitySizeRow.quality_id == size.quality_id,
                    )
                )
                if row is None:
                    row = CompatQualitySizeRow(
                        surface=size.surface, quality_id=size.quality_id, min_size=size.minimum
                    )
                    session.add(row)
                row.min_size = size.minimum
                row.max_size = size.maximum
                row.preferred_size = size.preferred
        return tuple(sizes)

    def forget(self, rows: Sequence[tuple[str, int]]) -> None:
        """Drop the stored limits of these ``(surface, quality_id)`` rows in one transaction.

        Each surface answers its default for them again. Forgetting a quality
        nothing has written is not an error: either way the row is left holding
        the captured default. All rows go or none do, so a reset of a whole
        table is never half done.
        """

        with store_session(self._engine) as session, session.begin():
            for surface, quality_id in rows:
                session.execute(
                    delete(CompatQualitySizeRow).where(
                        CompatQualitySizeRow.surface == surface,
                        CompatQualitySizeRow.quality_id == quality_id,
                    )
                )

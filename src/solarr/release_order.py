"""The tie-break keys upstream's ``DownloadDecisionComparer`` applies after quality.

Each key is higher-is-better and media-kind-blind; the order they are applied
in lives in ``solarr.acquisition_judging._ordered`` (ADR-0022 Decision 3,
amendment). Pure over its inputs.
"""

from __future__ import annotations

import math
from datetime import datetime

__all__ = [
    "PREFERRED_PROTOCOL",
    "age_rank",
    "peer_rank",
    "protocol_rank",
]

#: Upstream's default delay profile prefers usenet (``PreferredProtocol = 1``);
#: Solarr has no delay profiles, so every release is compared against it.
PREFERRED_PROTOCOL = "usenet"

#: Below every dated release: upstream refuses a feed item without a
#: ``pubDate``, so it never compares an undated one.
_UNDATED = -1_000_000


def protocol_rank(protocol: str) -> int:
    """``CompareProtocol``: the preferred protocol first."""

    return int(protocol == PREFERRED_PROTOCOL)


def _magnitude(count: int | None) -> int:
    return round(math.log10(count)) if count is not None and count > 0 else 0


def peer_rank(seeders: int | None, peers: int | None) -> tuple[int, int]:
    """``ComparePeersIfTorrent``: seeders, then peers, each as ``Round(Log10(n))``.

    So 4 and 31 seeders tie and 32 beats them; unknown or none ranks 0.
    Python's ``round`` is banker's rounding, as .NET's ``Math.Round``.
    """

    return _magnitude(seeders), _magnitude(peers)


def age_rank(published: datetime | None, now: datetime) -> int:
    """``CompareAgeIfUsenet``: newer posts first, in upstream's buckets.

    Under an hour old 1000, up to a day 100, up to seven whole days 10, then
    ``-Round(Log10(days))``, so 8 to 31 days tie and 32 days ranks below them.
    """

    if published is None:
        return _UNDATED
    hours = (now - published).total_seconds() / 3600
    if hours < 1:
        return 1000
    if hours <= 24:
        return 100
    # TimeSpan.Days: whole days, truncated.
    days = int(hours // 24)
    if days <= 7:
        return 10
    return -round(math.log10(days))

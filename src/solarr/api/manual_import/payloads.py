"""Native JSON payload projections for manual import."""

from __future__ import annotations

from solarr.media import ItemGroup


def item_group_payload(group: ItemGroup) -> dict[str, object]:
    """The section one item sits in, as its media type divides the target.

    ``label`` travels beside ``kind`` and ``number`` rather than instead of
    them: a client that knows the division renders the number in its reader's
    language, and one that has never seen this division shows the host's own
    heading rather than dropping the section.
    """

    return {
        "key": group.key,
        "kind": group.kind,
        "number": group.number,
        "label": group.label,
        "order": group.order,
    }

"""Route-shape check for the compatibility tag surfaces."""

from __future__ import annotations

from typing import Any, cast

from solarr.compat.tags import routes


def test_both_surfaces_mount_the_tag_read_create_and_rename() -> None:
    built = routes(lambda _request: cast(Any, None), lambda _request: True)
    operations = {(route.path, method) for route in built for method in route.methods or ()}

    assert operations == {
        ("/radarr/api/v3/tag", "GET"),
        ("/radarr/api/v3/tag", "HEAD"),
        ("/radarr/api/v3/tag", "POST"),
        ("/radarr/api/v3/tag/{remote_id:int}", "PUT"),
        ("/sonarr/api/v3/tag", "GET"),
        ("/sonarr/api/v3/tag", "HEAD"),
        ("/sonarr/api/v3/tag", "POST"),
        ("/sonarr/api/v3/tag/{remote_id:int}", "PUT"),
    }

"""A release name is read in time quadratic in its length, so its length is bounded."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from solarr.api.app import create_app
from solarr.api.kernel import MAX_NAME_LENGTH

HEADERS = {"X-Api-Key": "api-secret"}
NAME = "Show.S01E01.1080p.WEB-DL-GROUP"


@pytest.mark.parametrize(
    ("route", "field"),
    [
        ("/api/v1/resolve", "input"),
        ("/api/v1/resolve-path", "input"),
        ("/api/v1/custom-formats/test", "title"),
    ],
)
def test_a_name_past_the_bound_is_refused_unread(tmp_path: Path, route: str, field: str) -> None:
    with TestClient(create_app(tmp_path / "library.db", "api-secret")) as client:
        longest = client.post(
            route, headers=HEADERS, json={field: NAME.rjust(MAX_NAME_LENGTH, "a")}
        )
        over = client.post(
            route, headers=HEADERS, json={field: NAME.rjust(MAX_NAME_LENGTH + 1, "a")}
        )
    assert longest.status_code == 200, longest.text
    assert over.status_code == 422

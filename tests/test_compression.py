"""What the host compresses, and the headers that keep caches and ranges right (ADR-0086)."""

from __future__ import annotations

import gzip
import json
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from solarr.api import create_app

API_KEY = "api-secret"
KEY = {"X-Api-Key": API_KEY}

ASSET = "/assets/application-ABC123.js"
PLAIN = b"globalThis.solarr = true;" * 100
# The host sends the build's copies as they are, so any distinct bytes stand in.
COPIES = {"br": b"the Brotli copy of the application", "gzip": gzip.compress(PLAIN)}
SHELL = "<!doctype html><title>Solarr</title>" + "<p>library</p>" * 200


@pytest.fixture
def frontend(tmp_path: Path) -> Path:
    root = tmp_path / "frontend"
    assets = root / "assets"
    assets.mkdir(parents=True)
    (root / "index.html").write_text(SHELL)
    (assets / "application-ABC123.js").write_bytes(PLAIN)
    (assets / "application-ABC123.js.br").write_bytes(COPIES["br"])
    (assets / "application-ABC123.js.gz").write_bytes(COPIES["gzip"])
    (assets / "uncopied.js").write_bytes(PLAIN)
    return root


@pytest.fixture
def client(tmp_path: Path, frontend: Path) -> Iterator[TestClient]:
    app = create_app(tmp_path / "library.db", API_KEY, frontend_root=frontend)
    with TestClient(app) as started:
        # The test client offers gzip by itself; each test says what it accepts.
        del started.headers["Accept-Encoding"]
        yield started


def _raw(
    client: TestClient, path: str, headers: dict[str, str] | None = None
) -> tuple[int, dict[str, str], bytes]:
    """Status, headers and the body as it was sent, not decoded."""

    with client.stream("GET", path, headers=headers) as response:
        # `get_list` would hide a header sent twice behind one joined value.
        names = [name.lower() for name, _ in response.headers.multi_items()]
        assert len(names) == len(set(names)), names
        return response.status_code, dict(response.headers), b"".join(response.iter_raw())


@pytest.mark.parametrize(
    ("accepted", "coding"),
    [
        ("gzip, deflate, br, zstd", "br"),
        ("gzip, deflate", "gzip"),
        ("GZIP", "gzip"),
        ("br;q=0, gzip", "gzip"),
        ("br;q=0.1, gzip;q=0.9", "gzip"),
        ("*", "br"),
        ("br;q=0, *", "gzip"),
        ("gzip;q=0", None),
        ("gzip; q=0.0, br;q=0.000", None),
        ("br;q=nonsense", None),
        ("identity", None),
        ("", None),
        (None, None),
    ],
)
def test_an_asset_is_sent_as_the_best_copy_the_client_accepts(
    client: TestClient, accepted: str | None, coding: str | None
) -> None:
    headers = {} if accepted is None else {"Accept-Encoding": accepted}
    status, answered, body = _raw(client, ASSET, headers)

    assert status == 200
    assert answered.get("content-encoding") == coding
    assert body == (PLAIN if coding is None else COPIES[coding])
    assert answered["content-length"] == str(len(body))
    assert answered["content-type"].startswith("text/javascript")
    assert answered["vary"] == "Accept-Encoding"
    assert answered["cache-control"] == "public, max-age=31536000, immutable"


def test_each_copy_revalidates_as_itself(client: TestClient) -> None:
    accepted = ("br", "gzip", "identity")
    tags = {
        coding: _raw(client, ASSET, {"Accept-Encoding": coding})[1]["etag"] for coding in accepted
    }
    assert len(set(tags.values())) == 3

    for coding in accepted:
        for held, tag in tags.items():
            status, headers, body = _raw(
                client, ASSET, {"Accept-Encoding": coding, "If-None-Match": tag}
            )
            assert status == (304 if held == coding else 200)
            assert headers["etag"] == tags[coding]
            assert headers["vary"] == "Accept-Encoding"
            if status == 304:
                assert body == b""
                assert "content-encoding" not in headers


@pytest.mark.parametrize("coding", ["br", "gzip"])
def test_a_head_and_a_range_describe_the_compressed_copy(client: TestClient, coding: str) -> None:
    accept = {"Accept-Encoding": coding}
    copy = COPIES[coding]

    head = client.head(ASSET, headers=accept)
    assert head.content == b""
    assert head.headers["content-encoding"] == coding
    assert head.headers["content-length"] == str(len(copy))

    ranged = accept | {"Range": "bytes=4-9", "If-Range": head.headers["etag"]}
    status, headers, body = _raw(client, ASSET, ranged)
    assert (status, body) == (206, copy[4:10])
    assert headers["content-range"] == f"bytes 4-9/{len(copy)}"
    assert headers["content-encoding"] == coding
    assert headers["vary"] == "Accept-Encoding"

    # The rest of one copy never completes another.
    plain = _raw(client, ASSET)[1]["etag"]
    status, _, body = _raw(client, ASSET, ranged | {"If-Range": plain})
    assert (status, body) == (200, copy)


def test_an_asset_without_copies_is_still_served(client: TestClient) -> None:
    status, headers, body = _raw(client, "/assets/uncopied.js", {"Accept-Encoding": "br"})
    assert (status, body) == (200, PLAIN)
    assert "content-encoding" not in headers
    assert headers["vary"] == "Accept-Encoding"

    missing = client.get("/assets/missing.js", headers={"Accept-Encoding": "br, gzip"})
    assert missing.status_code == 404
    assert client.post(ASSET, headers={"Accept-Encoding": "br"}).status_code == 405


@pytest.mark.parametrize("path", ["/", "/openapi.json"])
def test_other_answers_are_compressed_as_they_leave(client: TestClient, path: str) -> None:
    _, plain_headers, plain = _raw(client, path, KEY)
    status, headers, body = _raw(client, path, KEY | {"Accept-Encoding": "br, gzip"})

    assert status == 200
    assert "content-encoding" not in plain_headers
    assert plain_headers["content-length"] == str(len(plain))
    assert headers["content-encoding"] == "gzip"
    assert gzip.decompress(body) == plain
    assert len(body) < len(plain) / 2
    assert headers["vary"] == plain_headers["vary"] == "Accept-Encoding"

    refused = _raw(client, path, KEY | {"Accept-Encoding": "gzip;q=0"})
    assert "content-encoding" not in refused[1]
    assert refused[2] == plain


def test_a_small_answer_is_left_alone(client: TestClient) -> None:
    _, headers, body = _raw(client, "/api/v1/health", KEY | {"Accept-Encoding": "gzip"})
    assert "content-encoding" not in headers
    assert json.loads(body) == {"status": "ok"}


def test_a_body_compressed_as_it_leaves_offers_no_ranges_and_a_weak_etag(
    client: TestClient,
) -> None:
    """Both validators name the file on disk, whose bytes this response does not hold."""

    accept = {"Accept-Encoding": "gzip"}
    strong = _raw(client, "/")[1]["etag"]
    headers = _raw(client, "/", accept)[1]
    assert headers["etag"] == f"W/{strong}"
    assert "accept-ranges" not in headers

    status, held, body = _raw(client, "/", accept | {"If-None-Match": headers["etag"]})
    assert (status, body) == (304, b"")
    assert held["vary"] == "Accept-Encoding"

    resumed = accept | {"Range": "bytes=2-8", "If-Range": headers["etag"]}
    assert _raw(client, "/", resumed)[0] == 200
    status, partial, body = _raw(client, "/", accept | {"Range": "bytes=2-8"})
    assert (status, body) == (206, SHELL.encode()[2:9])
    assert "content-encoding" not in partial


def test_a_compat_answer_keeps_upstreams_headers(client: TestClient) -> None:
    path = "/sonarr/api/v3/qualitydefinition"
    _, plain_headers, plain = _raw(client, path, KEY)
    _, headers, body = _raw(client, path, KEY | {"Accept-Encoding": "gzip"})

    assert headers.pop("content-encoding") == "gzip"
    assert gzip.decompress(body) == plain
    del headers["content-length"], plain_headers["content-length"]
    assert headers == plain_headers
    assert headers["vary"] == "Accept-Encoding"


def test_a_compat_failure_is_never_compressed(client: TestClient) -> None:
    """Upstream's error pipeline runs outside its compression, whatever the size.

    Its ``Startup.cs`` registers ``UseExceptionHandler`` before
    ``UseResponseCompression``; the captured failures carry no ``Vary``.
    """

    body = {
        "name": "long " * 400,
        "includeCustomFormatWhenRenaming": False,
        "specifications": [
            {
                "name": "x265",
                "implementation": "ReleaseTitleSpecification",
                "negate": False,
                "required": False,
                "fields": [{"name": "value", "value": "x265"}],
            }
        ],
    }
    path = "/radarr/api/v3/customformat"
    accept = KEY | {"Accept-Encoding": "gzip"}
    assert client.post(path, json=body, headers=accept).status_code == 201
    refused = client.post(path, json=body, headers=accept)

    assert refused.status_code == 400
    assert len(refused.content) > 2000
    assert "content-encoding" not in refused.headers
    assert "vary" not in refused.headers


def test_signalr_negotiation_answers_a_client_that_accepts_gzip(client: TestClient) -> None:
    """The messages themselves are covered over a real socket in ``test_server.py``."""

    answer = client.post(
        f"/sonarr/signalr/messages/negotiate?access_token={API_KEY}",
        headers={"Accept-Encoding": "gzip"},
    )
    assert answer.status_code == 200
    assert answer.headers["vary"] == "Accept-Encoding"
    assert answer.json()["availableTransports"]

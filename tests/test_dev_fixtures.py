"""Persistent fixtures retain real download payloads across service restarts."""

from pathlib import Path

import pytest
from docker.exit import usenet
from docker.fixture import serve


def test_torrent_survives_catalogue_restart_and_rejects_path_traversal(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(serve, "CATALOGUE_DIR", str(tmp_path / "catalogue"))
    monkeypatch.setattr(serve, "MEDIA_FILE", "")
    original = serve.Catalogue()
    release = original.register("Lab.Movie.1982.1080p.BluRay.x264-GRP")

    restarted = serve.Catalogue()
    assert restarted.torrent(release) == original.torrent(release)
    assert restarted.payload(release) == original.payload(release)
    assert len(restarted.payload(release) or b"") == serve.PAYLOAD_SIZE
    outside = tmp_path / "outside"
    outside.write_text("not a catalogue entry")
    assert restarted.payload("../outside") is None
    assert restarted.torrent("0" * 16) is None


def test_usenet_survives_restart_with_playable_payload(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    payload = tmp_path / "test.mkv"
    payload.write_bytes(b"local playable file stand-in\x00\xff")
    monkeypatch.setattr(usenet, "CATALOGUE_DIR", str(tmp_path / "catalogue"))
    monkeypatch.setattr(usenet, "MEDIA_FILE", str(payload))
    title = "Lab.Show.S01E02.1080p.WEB-DL.x265-GRP"
    original = usenet.Catalogue()
    release = original.register(title)
    message = f"<{release}@{usenet.HOST_NAME}>"

    restarted = usenet.Catalogue()
    assert restarted.nzb(release) == original.nzb(release)
    assert restarted.article(message) == usenet.yenc(f"{title}.mkv", payload.read_bytes())
    assert restarted.article("<../outside@usenet>") is None
    assert restarted.nzb("0" * 16) is None

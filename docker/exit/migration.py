"""Prove rich Sonarr/Radarr migration through the built distribution.

Run from the repository root with ``uv run python docker/exit/migration.py``
after building the exit image. Reuses the existing synthetic importer fixtures;
these are upstream-shaped SQLite files, not versioned user backups. Every run
creates a new private directory and never mounts a user library into Docker.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import runpy
import sqlite3
import subprocess
import tempfile
from pathlib import Path
from typing import Any


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> None:
    if not __debug__:
        raise RuntimeError("Migration verification requires assertions; do not use Python -O")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--image", default="solarr-exit-solarr")
    arguments = parser.parse_args()
    image_id = subprocess.run(
        ["docker", "image", "inspect", arguments.image, "--format", "{{.Id}}"],
        check=True,
        capture_output=True,
        text=True,
        timeout=30,
    ).stdout.strip()
    directory = Path(tempfile.mkdtemp(prefix="solarr-migration-drill-"))
    fixtures = runpy.run_path("tests/test_importers.py")

    def cli(*command: str) -> Any:
        try:
            result = subprocess.run(
                [
                    "docker",
                    "run",
                    "--rm",
                    "--network",
                    "none",
                    "--user",
                    f"{os.getuid()}:{os.getgid()}",
                    "-v",
                    f"{directory}:/drill",
                    "--entrypoint",
                    "solarr",
                    image_id,
                    "--database",
                    "/drill/imported.db",
                    *command,
                ],
                check=True,
                capture_output=True,
                text=True,
                timeout=90,
            )
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as error:
            failure = directory / "cli-failure.txt"
            failure.write_text(
                f"Command: {command!r}\n{error.stdout or ''}\n{error.stderr or ''}\n"
            )
            failure.chmod(0o600)
            raise RuntimeError(f"Distribution CLI failed; diagnostics: {failure}") from error
        return json.loads(result.stdout)

    sources: dict[str, dict[str, str]] = {}
    reports: dict[str, list[Any]] = {}
    for kind in ("sonarr", "radarr"):
        source_directory = directory / kind
        source_directory.mkdir(mode=0o700)
        supported = json.dumps([fixtures["_specification"]("ReleaseTitleSpecification", "x265")])
        partial = json.dumps(
            [
                fixtures["_specification"]("ReleaseTitleSpecification", "remux"),
                fixtures["_specification"]("IndexerFlagSpecification", 1),
            ]
        )
        profile = (
            1,
            f"{kind} HD",
            2,
            fixtures["_items"]("HDTV-720p", "WEBDL-1080p", "Bluray-1080p"),
            -100,
            50,
            0,
            json.dumps([{"format": 1, "score": 300}]),
        )
        source = fixtures[f"_{kind}"](
            source_directory,
            formats=[(1, f"{kind} HEVC", supported), (2, f"{kind} Partial", partial)],
            profiles=[profile],
            profile_assignments={1: 1},
        )
        source.chmod(0o400)
        sources[kind] = {"sha256": digest(source), "fixture": f"tests/test_importers.py::_{kind}"}
        reports[kind] = [cli("import", kind, f"/drill/{kind}/{kind}.db")]

    profiles = cli("quality-profile", "list")
    formats = cli("custom-format", "list")
    for kind in sources:
        profile = next(row for row in profiles if row["key"] == f"{kind}-hd")
        assert profile["groups"] == [["hdtv-720p"], ["webdl-1080p"], ["bluray-1080p"]]
        assert profile["cutoff"] == "webdl-1080p"
        assert profile["cutoff_format_score"] == 50
        assert profile["min_format_score"] == -100
        assert profile["upgrade_allowed"] is False
        assert profile["format_scores"] == {f"{kind}-hevc": 300}
        for suffix, enabled, pattern in (("hevc", True, "x265"), ("partial", False, "remux")):
            custom = next(row for row in formats if row["key"] == f"{kind}-{suffix}")
            assert custom["enabled"] is enabled
            assert len(custom["specifications"]) == 1
            assert custom["specifications"][0]["kind"] == "release-title"
            assert custom["specifications"][0]["parameters"] == {"pattern": pattern}
        reports[kind].append(cli("import", kind, f"/drill/{kind}/{kind}.db"))
        for report in reports[kind]:
            assert report["notes"] == [
                {
                    "detail": "IndexerFlagSpecification has no equivalent here",
                    "kind": "custom-format",
                    "source_id": 2,
                }
            ]
        source = directory / kind / f"{kind}.db"
        assert digest(source) == sources[kind]["sha256"]
        assert not list(source.parent.glob(f"{kind}.db-*"))

    assert cli("quality-profile", "list") == profiles
    assert cli("custom-format", "list") == formats
    with sqlite3.connect(f"file:{directory}/imported.db?mode=ro", uri=True) as connection:
        assert connection.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
        assert connection.execute("PRAGMA foreign_key_check").fetchall() == []
        assignments = connection.execute(
            "SELECT owner, target_key, profile_key FROM target_quality_profiles ORDER BY owner"
        ).fetchall()
        assert assignments == [
            ("movie", "blade-runner", "radarr-hd"),
            ("tv", "the-expanse", "sonarr-hd"),
        ]
        files = connection.execute("SELECT owner, path FROM item_files ORDER BY owner").fetchall()
        assert files == [
            ("movie", "/movies/blade-runner/Blade.Runner.1982.1080p.WEB-DL.mkv"),
            ("tv", "/tv/show/S01E01.mkv"),
        ]
        revision = connection.execute("SELECT version_num FROM alembic_version").fetchone()
    report = directory / "report.json"
    report.write_text(
        json.dumps(
            {
                "image": arguments.image,
                "imageId": image_id,
                "sourceVersions": "synthetic; unknown",
                "sources": sources,
                "imports": reports,
                "profiles": profiles,
                "formats": formats,
                "assignments": assignments,
                "files": files,
                "revision": revision,
                "sourceUnchanged": True,
                "repeatStable": True,
                "integrity": "ok",
            },
            indent=2,
        )
        + "\n"
    )
    for path in directory.rglob("*.db"):
        path.chmod(0o400 if path.name != "imported.db" else 0o600)
    report.chmod(0o600)
    print(
        f"migration: PASS — profiles, disabled partial formats, assignments and sources: {report}"
    )


if __name__ == "__main__":
    main()

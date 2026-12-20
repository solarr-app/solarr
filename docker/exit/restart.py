"""Distribution drill for restart-safe acquisition and replacement upgrades.

Run on the host against a fresh ``docker/exit/compose.yaml`` stack.  The
driver deliberately restarts only Solarr after each grab, then uses read-only
API calls until the startup acquisition monitor imports the durable work.
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
from itertools import pairwise
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError

from dossier import (
    COMPOSE_FILE,
    EPISODE_CORRECT,
    EPISODE_PATH,
    MOVIE_CORRECT,
    MOVIE_PATH,
    MOVIE_TARGET,
    PAYLOAD_SIZE,
    SERIES_TARGET,
    DossierFailure,
    Terminal,
    api,
    provision,
    require,
    wait_for,
)

MOVIE_ITEM = "default"
EPISODE_ITEM = "s01e02"
MOVIE_WEB = "Blade.Runner.1982.1080p.WEB-DL.x265-GRP"
EPISODE_BLURAY = "Show.Name.S01E02.1080p.BluRay.x264-GRP"
EVIDENCE_PATH = Path(
    os.environ.get(
        "G003_EVIDENCE",
        Path(__file__).with_name("runtime").joinpath("restart-evidence.json"),
    )
)


def compose(*arguments: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["docker", "compose", "-f", COMPOSE_FILE, *arguments],
        capture_output=True,
        text=True,
        check=True,
    )


def restart_solarr() -> dict[str, object]:
    before = container_identity("solarr")
    result = compose("restart", "solarr")
    after = container_identity("solarr")
    require(
        before["container_id"] == after["container_id"], "restart recreated the Solarr container"
    )
    wait_for("Solarr health after restart", lambda: api("GET", "/api/v1/health"), timeout=90.0)
    return {
        "before": before,
        "after": after,
        "output": result.stderr.strip() or result.stdout.strip(),
    }


def container_identity(service: str) -> dict[str, str]:
    container_id = compose("ps", "-q", service).stdout.strip()
    require(bool(container_id), f"compose service {service!r} has no running container")
    result = subprocess.run(
        ["docker", "inspect", container_id],
        capture_output=True,
        text=True,
        check=True,
    )
    document = json.loads(result.stdout)[0]
    return {
        "container_id": container_id,
        "image_reference": document["Config"]["Image"],
        "image_id": document["Image"],
    }


def expected_digest(release_title: str) -> str:
    payload = bytearray()
    counter = 0
    while len(payload) < PAYLOAD_SIZE:
        payload += hashlib.sha256(f"{release_title}:{counter}".encode()).digest()
        counter += 1
    return hashlib.sha256(bytes(payload[:PAYLOAD_SIZE])).hexdigest()


def file_facts(path: str) -> dict[str, object]:
    script = """
import hashlib, json, pathlib, sys
path = pathlib.Path(sys.argv[1])
payload = path.read_bytes()
print(json.dumps({
    "path": str(path),
    "size": len(payload),
    "sha256": hashlib.sha256(payload).hexdigest(),
    "temporary_files": sorted(str(item) for item in pathlib.Path("/library").rglob("*.solarr-import")),
}))
"""
    result = compose("exec", "-T", "solarr", "python", "-c", script, path)
    return json.loads(result.stdout)


def history(acquisition_id: str) -> list[dict[str, object]]:
    return api("GET", f"/api/v1/acquisitions/{acquisition_id}/history")


def assert_history(acquisition_id: str) -> list[dict[str, object]]:
    entries = history(acquisition_id)
    pairs = [(entry["state"], entry["message"]) for entry in entries]
    require(
        sum(pair == ("grabbed", "transfer started") for pair in pairs) == 1,
        f"{acquisition_id}: expected one transfer start: {pairs}",
    )
    require(
        sum(entry["state"] == "imported" for entry in entries) == 1
        and entries[-1]["state"] == "imported",
        f"{acquisition_id}: expected one terminal import: {pairs}",
    )
    require(
        all(previous != current for previous, current in pairwise(pairs)),
        f"{acquisition_id}: duplicate history diagnostic: {pairs}",
    )
    require(
        all(entry["acquisition"] == acquisition_id for entry in entries),
        f"{acquisition_id}: history contains another acquisition: {entries}",
    )
    return entries


def wait_for_automatic_import(acquisition_id: str, target: str) -> dict[str, object]:
    def imported() -> dict[str, object] | None:
        record = api("GET", f"/api/v1/acquisitions/{acquisition_id}")
        if record["state"] == "failed":
            raise Terminal(f"{target}: automatic import failed: {record['message']}")
        return record if record["state"] == "imported" else None

    return wait_for(f"{target} automatic import", imported, timeout=180.0, interval=2.0)


def assign(target: str, profile: str) -> dict[str, object]:
    result = api(
        "PUT",
        "/api/v1/quality-profile-assignments",
        {"target": target, "profile": profile},
    )
    require(result["assigned"] == profile, f"{target}: profile was not assigned: {result}")
    return result


def acquire_web(target: str, item: str, release: str, path: str) -> dict[str, Any]:
    grabbed = api("POST", "/api/v1/acquisitions", {"target": target, "items": [item]})
    require(grabbed["state"] == "grabbed", f"{target}: expected grabbed: {grabbed}")
    require(grabbed["release"]["title"] == release, f"{target}: wrong WEB-DL: {grabbed}")
    require(grabbed["release"]["protocol"] == "usenet", f"{target}: wrong protocol: {grabbed}")
    require(grabbed["download_client"] == "sab", f"{target}: wrong client: {grabbed}")
    require(grabbed["profile"] == "exit-web", f"{target}: wrong profile: {grabbed}")

    restarted = restart_solarr()
    final = wait_for_automatic_import(grabbed["id"], target)
    require(final["id"] == grabbed["id"], f"{target}: acquisition identity changed")
    require(final["files"] == [path], f"{target}: wrong destination: {final['files']}")
    facts = file_facts(path)
    require(facts["size"] == PAYLOAD_SIZE, f"{target}: wrong file size: {facts}")
    require(facts["sha256"] == expected_digest(release), f"{target}: wrong WEB-DL bytes: {facts}")
    require(facts["temporary_files"] == [], f"{target}: temporary imports remain: {facts}")
    return {
        "grabbed": grabbed,
        "restart": restarted,
        "imported": final,
        "file": facts,
        "history": assert_history(grabbed["id"]),
    }


def configure_bluray_upgrades() -> dict[str, object]:
    profile = api("GET", "/api/v1/quality-profiles/exit")
    body = {key: value for key, value in profile.items() if key != "id"}
    body["cutoff"] = "bluray-1080p"
    updated = api("PUT", "/api/v1/quality-profiles/exit", body)
    require(updated["cutoff"] == "bluray-1080p", f"upgrade cutoff was not stored: {updated}")
    return {
        "profile": updated,
        "assignments": [assign(MOVIE_TARGET, "exit"), assign(SERIES_TARGET, "exit")],
    }


def assert_single_item_file(
    target: str, item: str, path: str, acquisition_id: str, release: str
) -> dict[str, object]:
    rows = [entry for entry in api("GET", "/api/v1/item-files") if entry["target"] == target]
    require(len(rows) == 1, f"{target}: expected one item file, got {rows}")
    row = rows[0]
    require(row["item"] == item, f"{target}: wrong item file: {row}")
    require(row["path"] == path, f"{target}: replacement changed path: {row}")
    require(row["quality"] == "bluray-1080p", f"{target}: wrong replacement quality: {row}")
    require(row["acquisition"] == acquisition_id, f"{target}: wrong replacement acquisition: {row}")
    require(row["release_title"] == release, f"{target}: wrong replacement release: {row}")
    return row


def main() -> int:
    evidence: dict[str, Any] = {"status": "running"}
    try:
        provisioned = provision()
        evidence["provisioned"] = provisioned
        evidence["images"] = {
            service: container_identity(service)
            for service in ("solarr", "qbittorrent", "sabnzbd", "fixture", "usenet")
        }

        evidence["web_assignments"] = [
            assign(MOVIE_TARGET, "exit-web"),
            assign(SERIES_TARGET, "exit-web"),
        ]
        initial: dict[str, dict[str, Any]] = {}
        evidence["initial"] = initial
        initial[MOVIE_TARGET] = acquire_web(MOVIE_TARGET, MOVIE_ITEM, MOVIE_WEB, MOVIE_PATH)
        initial[SERIES_TARGET] = acquire_web(
            SERIES_TARGET, EPISODE_ITEM, EPISODE_CORRECT, EPISODE_PATH
        )

        evidence["upgrade_policy"] = configure_bluray_upgrades()
        unmet = api("GET", "/api/v1/cutoff-unmet")
        require(
            {row["target"] for row in unmet} == {MOVIE_TARGET, SERIES_TARGET},
            f"wrong upgrade set: {unmet}",
        )
        evidence["cutoff_unmet"] = unmet

        started = api("POST", "/api/v1/upgrades")
        require(len(started) == 2, f"expected two upgrades, got {started}")
        by_target = {record["target"]: record for record in started}
        require(
            set(by_target) == {MOVIE_TARGET, SERIES_TARGET}, f"wrong upgrade targets: {started}"
        )
        expected = {
            MOVIE_TARGET: (MOVIE_ITEM, MOVIE_PATH, MOVIE_CORRECT),
            SERIES_TARGET: (EPISODE_ITEM, EPISODE_PATH, EPISODE_BLURAY),
        }
        for target, (_, _, release) in expected.items():
            record = by_target[target]
            require(record["state"] == "grabbed", f"{target}: upgrade was not grabbed: {record}")
            require(record["release"]["title"] == release, f"{target}: wrong upgrade: {record}")
            require(
                record["release"]["protocol"] == "torrent", f"{target}: wrong protocol: {record}"
            )
            require(record["download_client"] == "qbt", f"{target}: wrong client: {record}")

        upgrade_restart = restart_solarr()
        upgraded: dict[str, object] = {}
        for target, (item, path, release) in expected.items():
            record = by_target[target]
            final = wait_for_automatic_import(record["id"], target)
            require(final["id"] == record["id"], f"{target}: upgrade identity changed")
            require(final["files"] == [path], f"{target}: upgrade changed destination: {final}")
            facts = file_facts(path)
            require(
                facts["sha256"] == expected_digest(release),
                f"{target}: wrong Bluray bytes: {facts}",
            )
            require(
                facts["sha256"] != initial[target]["file"]["sha256"],
                f"{target}: upgrade did not replace the WEB-DL bytes",
            )
            require(facts["temporary_files"] == [], f"{target}: temporary imports remain: {facts}")
            before_repeat = assert_history(record["id"])
            repeated = api("POST", f"/api/v1/acquisitions/{record['id']}/import")
            after_repeat = history(record["id"])
            require(
                repeated["state"] == "imported",
                f"{target}: repeated import changed state: {repeated}",
            )
            require(after_repeat == before_repeat, f"{target}: repeated import appended history")
            upgraded[target] = {
                "grabbed": record,
                "imported": final,
                "file": facts,
                "item_file": assert_single_item_file(target, item, path, record["id"], release),
                "history_before_repeat": before_repeat,
                "history_after_repeat": after_repeat,
            }

        evidence["upgrade_restart"] = upgrade_restart
        evidence["upgraded"] = upgraded
        evidence["queue"] = api("GET", "/api/v1/acquisitions")
        evidence["history"] = api("GET", "/api/v1/acquisition-history")
        evidence["status"] = "passed"
        print(json.dumps(evidence, indent=2, sort_keys=True))
        print("restart dossier: PASS — WEB-DL and Bluray imports resumed after Solarr restarts")
        return 0
    except Exception as error:
        evidence["status"] = "failed"
        evidence["error"] = f"{type(error).__name__}: {error}"
        for label, path in (
            ("queue_at_failure", "/api/v1/acquisitions"),
            ("history_at_failure", "/api/v1/acquisition-history"),
            ("item_files_at_failure", "/api/v1/item-files"),
        ):
            try:
                evidence[label] = api("GET", path)
            except (
                HTTPError,
                URLError,
                OSError,
                DossierFailure,
                json.JSONDecodeError,
            ) as snapshot_error:
                evidence[label] = f"{type(snapshot_error).__name__}: {snapshot_error}"
        raise
    finally:
        EVIDENCE_PATH.parent.mkdir(parents=True, exist_ok=True)
        EVIDENCE_PATH.write_text(json.dumps(evidence, indent=2, sort_keys=True) + "\n")


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (DossierFailure, subprocess.CalledProcessError) as failure:
        print(f"restart dossier: FAIL — {failure}", file=sys.stderr)
        raise SystemExit(1) from None

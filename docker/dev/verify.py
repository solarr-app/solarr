"""Verify the persistent lab through real metadata, indexer and client paths.

The first run fills the movie and the second series episode.  Later runs read
the durable acquisitions and files, so verification is safe against a lab an
operator has kept and edited between sessions.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import uuid
from pathlib import Path
from typing import Any, cast
from urllib.error import URLError
from urllib.parse import quote
from urllib.request import Request, urlopen

try:
    from docker.dev.bootstrap import (
        MOVIE_PROFILE,
        NEWZNAB_URL,
        PROWLARR,
        SERIES_PROFILE,
        SOLARR,
        SOLARR_API_KEY,
        SOLARR_INTERNAL_URL,
        SOLARR_URL,
        TORZNAB_URL,
        LabFailure,
        field_value,
        objects,
        require,
        seed_library,
        wait_for,
    )
except ModuleNotFoundError:  # /lab is the script root inside the Solarr container.
    from bootstrap import (  # type: ignore[import-not-found, no-redef]
        MOVIE_PROFILE,
        NEWZNAB_URL,
        PROWLARR,
        SERIES_PROFILE,
        SOLARR,
        SOLARR_API_KEY,
        SOLARR_INTERNAL_URL,
        SOLARR_URL,
        TORZNAB_URL,
        LabFailure,
        field_value,
        objects,
        require,
        seed_library,
        wait_for,
    )

DOWNLOAD_ROOT = Path(os.environ.get("LAB_DOWNLOAD_ROOT", "/data/downloads"))
LIBRARY_ROOT = Path(os.environ.get("LAB_LIBRARY_ROOT", "/data/library"))
RESTORE_JOURNAL = Path(os.environ.get("LAB_UPGRADE_JOURNAL", "/config/lab-upgrade-restore.json"))
PAYLOAD_SIZE = 65536


def _poster(namespace: str, identifier: str) -> dict[str, object]:
    request = Request(
        f"{SOLARR_URL}/api/v1/metadata/{quote(namespace, safe='')}/{quote(identifier, safe='')}/poster",
        method="GET",
        headers={"X-Api-Key": SOLARR_API_KEY},
    )
    with urlopen(request, timeout=60) as response:
        body = response.read()
        content_type = response.headers.get_content_type()
    require(content_type.startswith("image/"), f"{namespace}:{identifier} poster is {content_type}")
    require(bool(body), f"{namespace}:{identifier} poster was empty")
    return {"content_type": content_type, "bytes": len(body)}


def verify_metadata() -> dict[str, Any]:
    evidence: dict[str, Any] = {}
    for label, query, kind, namespace, identifier in (
        ("movie", "Blade Runner", "movie", "tmdb", "78"),
        ("series", "Show Name", "series", "tvdb", "5001"),
    ):
        answer = SOLARR.query("/api/v1/metadata/search", {"query": query, "kind": kind})
        require(isinstance(answer, dict), f"metadata search for {query} returned no object")
        candidates = objects(answer.get("candidates"), f"metadata candidates for {query}")
        candidate = next(
            (
                item
                for item in candidates
                if item.get("namespace") == namespace and str(item.get("id")) == identifier
            ),
            None,
        )
        if candidate is None:
            raise LabFailure(f"metadata search for {query} did not return {namespace}:{identifier}")
        require(candidate.get("poster") is True, f"metadata search says {query} has no poster")
        evidence[label] = {"candidate": candidate, "poster": _poster(namespace, identifier)}
    return evidence


def verify_integrations() -> dict[str, Any]:
    instances: dict[str, dict[str, Any]] = {}
    probes: dict[str, Any] = {}
    for path, secrets in (
        ("metadata-providers", {"lab-tmdb": ["api_token"], "lab-tvdb": ["api_key"]}),
        ("download-clients", {"lab-qbt": ["password"], "lab-sab": ["api_key"]}),
    ):
        listed = objects(SOLARR.request("GET", f"/api/v1/{path}"), path)
        by_key = {str(item.get("key")): item for item in listed}
        missing = set(secrets) - set(by_key)
        require(not missing, f"missing {path}: {sorted(missing)}")
        for key, retained in secrets.items():
            item = by_key[key]
            require(item.get("enabled") is True, f"{path}/{key} is disabled")
            require(item.get("status") == "available", f"{path}/{key}: {item.get('message')}")
            configuration = item.get("configuration")
            if not isinstance(configuration, dict):
                raise LabFailure(f"{path}/{key} returned no configuration")
            candidate = {
                str(name): str(value)
                for name, value in cast(dict[object, object], configuration).items()
                if str(name) not in retained
            }
            tested = SOLARR.request(
                "POST",
                f"/api/v1/{path}/test",
                {
                    "plugin_id": item["plugin_id"],
                    "config_schema_version": item["config_schema_version"],
                    "configuration": candidate,
                    "instance_key": key,
                    "retain_secret_fields": retained,
                },
            )
            if not isinstance(tested, dict):
                raise LabFailure(f"{path}/{key} probe returned no object")
            tested = cast(dict[str, Any], tested)
            require(tested.get("ok") is True, f"{path}/{key} probe failed: {tested}")
            probes[key] = tested
            instances[key] = item

    p_indexers = objects(PROWLARR.request("GET", "/api/v1/indexer"), "Prowlarr indexers")
    p_apps = objects(PROWLARR.request("GET", "/api/v1/applications"), "Prowlarr applications")
    for name, implementation, endpoint in (
        ("solarr-lab-torrents", "Torznab", TORZNAB_URL),
        ("solarr-lab-usenet", "Newznab", NEWZNAB_URL),
    ):
        require(
            any(
                item.get("name") == name
                and item.get("implementation") == implementation
                and field_value(item, "baseUrl") == endpoint
                for item in p_indexers
            ),
            f"Prowlarr is missing {name}",
        )
    for name, implementation in (("solarr-lab-sonarr", "Sonarr"), ("solarr-lab-radarr", "Radarr")):
        surface = implementation.casefold()
        require(
            any(
                item.get("name") == name
                and item.get("implementation") == implementation
                and item.get("syncLevel") == "fullSync"
                and field_value(item, "baseUrl") == f"{SOLARR_INTERNAL_URL}/{surface}"
                for item in p_apps
            ),
            f"Prowlarr is missing {name}",
        )

    synced = objects(SOLARR.request("GET", "/api/v1/indexers"), "Solarr indexers")
    protocols = {item.get("plugin_id") for item in synced if item.get("provenance")}
    require(
        {"org.solarr.torznab", "org.solarr.newznab"} <= protocols,
        f"Prowlarr has not synced both protocols: {sorted(str(item) for item in protocols)}",
    )
    require(
        all(item.get("status") == "available" for item in synced if item.get("provenance")),
        "one or more Prowlarr-synced Solarr indexers are unavailable",
    )
    return {
        "native": {
            key: {"status": item.get("status"), "message": item.get("message")}
            for key, item in instances.items()
        },
        "probes": probes,
        "prowlarr": {"indexers": len(p_indexers), "applications": len(p_apps)},
        "synced_indexers": [
            {
                "key": item.get("key"),
                "plugin_id": item.get("plugin_id"),
                "status": item.get("status"),
            }
            for item in synced
            if item.get("provenance")
        ],
    }


def _target_details(owner: str, key: str) -> dict[str, Any]:
    answer = SOLARR.request("GET", f"/api/v1/library/{quote(owner, safe='')}/{quote(key, safe='')}")
    require(isinstance(answer, dict), f"library target {owner}/{key} returned no object")
    return answer


def _item_file(target: str, item: str) -> dict[str, Any] | None:
    files = objects(
        SOLARR.query("/api/v1/item-files", {"target": target}), f"item files for {target}"
    )
    return next((entry for entry in files if entry.get("item") == item), None)


def _existing_acquisition(target: str, item: str) -> dict[str, Any] | None:
    acquisitions = objects(SOLARR.request("GET", "/api/v1/acquisitions"), "acquisitions")
    matches = [
        entry
        for entry in acquisitions
        if entry.get("target") == target and entry.get("items") == [item]
    ]
    imported = next(
        (entry for entry in reversed(matches) if entry.get("state") == "imported"), None
    )
    active = next((entry for entry in reversed(matches) if entry.get("state") == "grabbed"), None)
    return imported or active


def _wait_import(record: dict[str, Any], target: str, item: str) -> dict[str, Any]:
    raw_id = record["id"]
    acquisition_id = quote(str(raw_id), safe="")

    def imported() -> dict[str, Any] | None:
        state = SOLARR.request("POST", f"/api/v1/acquisitions/{acquisition_id}/import")
        if not isinstance(state, dict):
            raise LabFailure(f"import {raw_id} returned no object")
        typed_state = cast(dict[str, Any], state)
        if typed_state.get("state") == "failed":
            raise LabFailure(f"{target}/{item} import failed: {typed_state.get('message')}")
        return typed_state if typed_state.get("state") == "imported" else None

    return wait_for(f"{target}/{item} import", imported, timeout=300, interval=2)


def _start(target: str, item: str) -> dict[str, Any]:
    record = SOLARR.request("POST", "/api/v1/acquisitions", {"target": target, "items": [item]})
    if not isinstance(record, dict):
        raise LabFailure(f"acquisition for {target}/{item} returned no object")
    return cast(dict[str, Any], record)


def _assert_transport(
    record: dict[str, Any], target: str, item: str, protocol: str, client: str
) -> None:
    require(record.get("state") in {"grabbed", "imported"}, f"{target}/{item}: {record}")
    release = record.get("release")
    if not isinstance(release, dict):
        raise LabFailure(f"{target}/{item} has no selected release")
    typed_release = cast(dict[str, Any], release)
    require(
        typed_release.get("protocol") == protocol,
        f"{target}/{item} used {typed_release.get('protocol')}",
    )
    require(
        record.get("download_client") == client,
        f"{target}/{item} used {record.get('download_client')}",
    )


def _acquire(target: str, item: str, protocol: str, client: str) -> dict[str, Any]:
    present = _item_file(target, item)
    record = _existing_acquisition(target, item)
    if present is not None:
        if record is None:
            raise LabFailure(f"{target}/{item} has a file but no durable acquisition")
        _assert_transport(record, target, item, protocol, client)
        return {"record": record, "file": present, "created": False}

    if record is None or record.get("state") != "grabbed":
        record = _start(target, item)
    _assert_transport(record, target, item, protocol, client)
    record = _wait_import(record, target, item)
    present = _item_file(target, item)
    if present is None:
        raise LabFailure(f"{target}/{item} imported without an item-file record")
    return {"record": record, "file": present, "created": True}


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _verify_file(entry: dict[str, Any]) -> dict[str, Any]:
    value = entry.get("path")
    if not isinstance(value, str):
        raise LabFailure(f"item file has no path: {entry}")
    destination = Path(value)
    require(destination.is_file(), f"imported file is missing: {destination}")
    require(destination.is_relative_to(LIBRARY_ROOT), f"import escaped library root: {destination}")
    size = destination.stat().st_size
    require(size == PAYLOAD_SIZE, f"{destination} is {size} bytes, expected {PAYLOAD_SIZE}")
    digest = _sha256(destination)
    sources = [
        candidate
        for candidate in DOWNLOAD_ROOT.rglob("*")
        if candidate.is_file()
        and not candidate.is_relative_to(LIBRARY_ROOT)
        and candidate.stat().st_size == size
        and _sha256(candidate) == digest
    ]
    require(sources, f"no retained download matches {destination}")
    hardlinks = [source for source in sources if source.samefile(destination)]
    require(hardlinks, f"{destination} was copied instead of hardlinked from {DOWNLOAD_ROOT}")
    with destination.open("rb") as handle:
        signature = handle.read(4)
    require(signature == b"\x1aE\xdf\xa3", f"{destination} is not a probeable Matroska file")
    stat = destination.stat()
    return {
        "path": str(destination),
        "size": size,
        "sha256": digest,
        "device": stat.st_dev,
        "inode": stat.st_ino,
        "hardlink_source": str(hardlinks[0]),
        "media": "matroska/ebml",
        "quality": entry.get("quality"),
    }


def _verify_history(record: dict[str, Any]) -> list[str]:
    identifier = quote(str(record.get("id")), safe="")
    history = objects(
        SOLARR.request("GET", f"/api/v1/acquisitions/{identifier}/history"),
        f"history for {identifier}",
    )
    states = [str(item.get("state")) for item in history]
    require(
        states and states[0] == "grabbed" and states[-1] == "imported", f"bad history: {states}"
    )
    return states


def _profile_body(profile: dict[str, Any]) -> dict[str, Any]:
    fields = (
        "key",
        "name",
        "groups",
        "language",
        "format_scores",
        "min_format_score",
        "cutoff",
        "cutoff_format_score",
        "upgrade_allowed",
        "min_upgrade_format_score",
    )
    return {field: profile[field] for field in fields}


def _entry_inode(entry: dict[str, Any] | None) -> tuple[int, int] | None:
    """Read an item-file inode without making cleanup depend on file validity."""

    if entry is None:
        return None
    value = entry.get("path")
    if not isinstance(value, str):
        return None
    try:
        stat = Path(value).stat()
    except OSError:
        return None
    return stat.st_dev, stat.st_ino


def _restore_hardlink(entry: dict[str, Any], expected_inode: tuple[int, int]) -> None:
    """Atomically relink an imported library path to its retained download."""

    value = entry.get("path")
    if not isinstance(value, str):
        raise LabFailure("Web restoration returned no library path")
    destination = Path(value)
    source = next(
        (
            candidate
            for candidate in DOWNLOAD_ROOT.rglob("*")
            if candidate.is_file()
            and (candidate.stat().st_dev, candidate.stat().st_ino) == expected_inode
        ),
        None,
    )
    if source is None:
        raise LabFailure("retained Web download for hardlink restoration is missing")
    temporary = destination.with_name(f".{destination.name}.lab-restore-{uuid.uuid4().hex}")
    created = False
    try:
        os.link(source, temporary)
        created = True
        temporary.replace(destination)
        created = False
    finally:
        if created:
            temporary.unlink(missing_ok=True)


def _write_restore_journal(
    series_target: str,
    episode_item: str,
    profile: dict[str, Any],
    before_file: dict[str, Any],
) -> None:
    document = {
        "target": series_target,
        "item": episode_item,
        "profile": _profile_body(profile),
        "inode": [before_file["device"], before_file["inode"]],
        "quality": before_file["quality"],
        "sha256": before_file["sha256"],
    }
    temporary = RESTORE_JOURNAL.with_suffix(".tmp")
    temporary.write_text(json.dumps(document, sort_keys=True))
    temporary.replace(RESTORE_JOURNAL)


def recover_interrupted_upgrade() -> dict[str, Any] | None:
    """Finish the restoration recorded before an optional upgrade mutates state."""

    if not RESTORE_JOURNAL.is_file():
        return None
    raw: object = json.loads(RESTORE_JOURNAL.read_text())
    if not isinstance(raw, dict):
        raise LabFailure(f"invalid upgrade restoration journal: {RESTORE_JOURNAL}")
    journal = cast(dict[str, Any], raw)
    target = journal.get("target")
    item = journal.get("item")
    profile = journal.get("profile")
    inode = journal.get("inode")
    quality = journal.get("quality")
    digest = journal.get("sha256")
    if (
        not isinstance(target, str)
        or not isinstance(item, str)
        or not isinstance(profile, dict)
        or not isinstance(inode, list)
        or not isinstance(quality, str)
        or not isinstance(digest, str)
    ):
        raise LabFailure(f"incomplete upgrade restoration journal: {RESTORE_JOURNAL}")
    typed_inode = cast(list[object], inode)
    if len(typed_inode) != 2 or not all(isinstance(value, int) for value in typed_inode):
        raise LabFailure(f"invalid inode in upgrade restoration journal: {RESTORE_JOURNAL}")
    typed_profile = cast(dict[str, Any], profile)
    expected_inode = (cast(int, typed_inode[0]), cast(int, typed_inode[1]))
    SOLARR.request("PUT", f"/api/v1/quality-profiles/{SERIES_PROFILE}", typed_profile)
    restored: dict[str, Any] | None = None
    current = _item_file(target, item)
    if current is None or current.get("quality") != quality:
        restored = _wait_import(_start(target, item), target, item)
    current = _item_file(target, item)
    if current is None or current.get("quality") != quality:
        raise LabFailure("interrupted upgrade recovery did not restore the original quality")
    if _entry_inode(current) != expected_inode:
        _restore_hardlink(current, expected_inode)
    current = _item_file(target, item)
    if current is None:
        raise LabFailure("interrupted upgrade recovery lost the item-file record")
    proof = _verify_file(current)
    require(proof["sha256"] == digest, "interrupted upgrade recovery restored the wrong payload")
    require(
        (proof["device"], proof["inode"]) == expected_inode,
        "interrupted upgrade recovery restored the wrong hardlink",
    )
    RESTORE_JOURNAL.unlink()
    return {"target": target, "item": item, "file_restored": restored is not None}


def verify_upgrade(series_target: str, episode_item: str) -> dict[str, Any]:
    """Temporarily upgrade S01E02, then restore its profile and Web file."""

    before = _item_file(series_target, episode_item)
    if before is None:
        raise LabFailure("upgrade scenario requires the base S01E02 import")
    before_file = _verify_file(before)
    original = SOLARR.request("GET", f"/api/v1/quality-profiles/{SERIES_PROFILE}")
    if not isinstance(original, dict):
        raise LabFailure("series profile returned no object")
    original = cast(dict[str, Any], original)
    upgrade_profile = _profile_body(original)
    groups = [list(group) for group in cast(list[list[str]], upgrade_profile["groups"])]
    if not any("bluray-1080p" in group for group in groups):
        groups.append(["bluray-1080p"])
    upgrade_profile["groups"] = groups
    upgrade_profile["cutoff"] = "bluray-1080p"
    _write_restore_journal(series_target, episode_item, original, before_file)
    SOLARR.request("PUT", f"/api/v1/quality-profiles/{SERIES_PROFILE}", upgrade_profile)

    upgraded_record: dict[str, Any] | None = None
    upgraded_file: dict[str, Any] | None = None
    upgraded_proof: dict[str, Any] | None = None
    restored_record: dict[str, Any] | None = None
    restored_file: dict[str, Any] | None = None
    restored_proof: dict[str, Any] | None = None
    upgrade_error: Exception | None = None
    try:
        started = _start(series_target, episode_item)
        release = started.get("release")
        require(started.get("state") == "grabbed", f"upgrade did not grab: {started}")
        if not isinstance(release, dict):
            raise LabFailure(f"upgrade selected no release: {started}")
        typed_release = cast(dict[str, Any], release)
        require(typed_release.get("protocol") == "torrent", f"upgrade was not torrent: {started}")
        require(started.get("download_client") == "lab-qbt", "upgrade did not use qBittorrent")
        upgraded_record = _wait_import(started, series_target, episode_item)
        upgraded_file = _item_file(series_target, episode_item)
        if upgraded_file is None:
            raise LabFailure("upgrade imported without an item-file record")
        require(upgraded_file.get("quality") == "bluray-1080p", "upgrade did not record Bluray")
        upgraded_proof = _verify_file(upgraded_file)
        require(
            (upgraded_proof["device"], upgraded_proof["inode"])
            != (before_file["device"], before_file["inode"]),
            "upgrade did not replace the Web hardlink",
        )
        original_source = Path(str(before_file["hardlink_source"]))
        require(original_source.is_file(), "upgrade removed the retained Web download")
        original_stat = original_source.stat()
        require(
            (original_stat.st_dev, original_stat.st_ino)
            == (before_file["device"], before_file["inode"]),
            "upgrade changed the retained Web download inode",
        )
    except Exception as error:  # noqa: BLE001 -- cleanup must run after every failure
        upgrade_error = error

    cleanup_error: Exception | None = None
    try:
        SOLARR.request("PUT", f"/api/v1/quality-profiles/{SERIES_PROFILE}", _profile_body(original))
        current = _item_file(series_target, episode_item)
        if _entry_inode(current) != (before_file["device"], before_file["inode"]):
            restored_record = _wait_import(
                _start(series_target, episode_item), series_target, episode_item
            )
            restored_file = _item_file(series_target, episode_item)
        else:
            restored_file = current
        if restored_file is None:
            raise LabFailure("Web restoration produced no item-file record")
        require(
            restored_file.get("quality") == before.get("quality"),
            "Web restoration did not restore the original quality",
        )
        expected_inode = (before_file["device"], before_file["inode"])
        if _entry_inode(restored_file) != expected_inode:
            _restore_hardlink(restored_file, expected_inode)
        restored_file = _item_file(series_target, episode_item)
        if restored_file is None:
            raise LabFailure("Web restoration lost the item-file record")
        restored_proof = _verify_file(restored_file)
        require(
            restored_proof["sha256"] == before_file["sha256"],
            "Web restoration did not restore the original payload",
        )
        require(
            (restored_proof["device"], restored_proof["inode"])
            == (before_file["device"], before_file["inode"]),
            "Web restoration did not restore the original hardlink",
        )
        RESTORE_JOURNAL.unlink(missing_ok=True)
    except Exception as error:  # noqa: BLE001 -- report cleanup beside the primary failure
        cleanup_error = error

    if upgrade_error is not None and cleanup_error is not None:
        raise ExceptionGroup(
            "upgrade failed and its profile/file cleanup also failed",
            [upgrade_error, cleanup_error],
        )
    if cleanup_error is not None:
        raise cleanup_error
    if upgrade_error is not None:
        raise upgrade_error
    if upgraded_record is None or upgraded_file is None or upgraded_proof is None:
        raise LabFailure("upgrade completed without evidence")

    if restored_record is None or restored_proof is None:
        raise LabFailure("upgrade completed without a restored Web acquisition")
    return {
        "before": before_file,
        "upgrade": {
            "acquisition": upgraded_record,
            "history": _verify_history(upgraded_record),
            "file": upgraded_proof,
        },
        "restored": {
            "acquisition": restored_record,
            "history": _verify_history(restored_record),
            "file": restored_proof,
            "profile": SERIES_PROFILE,
        },
    }


def verify_acquisitions(targets: dict[str, Any], *, upgrade: bool = False) -> dict[str, Any]:
    movie_seed = targets["movie"]
    series_seed = targets["series"]
    if not isinstance(movie_seed, dict) or not isinstance(series_seed, dict):
        raise LabFailure("seed identities missing")
    movie_seed = cast(dict[str, Any], movie_seed)
    series_seed = cast(dict[str, Any], series_seed)
    movie_target = str(movie_seed["target"])
    series_target = str(series_seed["target"])
    movie = _target_details(str(movie_seed["owner"]), str(movie_seed["key"]))
    series = _target_details(str(series_seed["owner"]), str(series_seed["key"]))
    require(movie.get("effective_profile") == MOVIE_PROFILE, "movie lab profile was changed")
    require(series.get("effective_profile") == SERIES_PROFILE, "series lab profile was changed")
    movie_items = objects(movie.get("items"), "movie items")
    series_items = objects(series.get("items"), "series items")
    require(len(movie_items) >= 1, "Blade Runner has no edition")
    episode = next(
        (item for item in series_items if item.get("ordering") == [1, 2]),
        None,
    )
    if episode is None:
        raise LabFailure("Show Name has no S01E02")

    acquired_movie = _acquire(movie_target, str(movie_items[0]["key"]), "torrent", "lab-qbt")
    acquired_series = _acquire(series_target, str(episode["key"]), "usenet", "lab-sab")
    evidence: dict[str, Any] = {}
    for label, acquisition in (("movie", acquired_movie), ("series", acquired_series)):
        record = acquisition["record"]
        item_file = acquisition["file"]
        if not isinstance(record, dict) or not isinstance(item_file, dict):
            raise LabFailure(f"{label} evidence missing")
        record = cast(dict[str, Any], record)
        item_file = cast(dict[str, Any], item_file)
        evidence[label] = {
            "created": acquisition["created"],
            "acquisition": record,
            "history": _verify_history(record),
            "file": _verify_file(item_file),
        }
    remaining = [
        item
        for item in objects(series.get("items"), "series items")
        if item.get("ordering") == [1, 1]
    ]
    require(remaining, "Show Name has no S01E01 missing target")
    require(
        _item_file(series_target, str(remaining[0]["key"])) is None,
        "Show Name S01E01 should remain available as a missing target",
    )
    if upgrade:
        evidence["upgrade"] = verify_upgrade(series_target, str(episode["key"]))
    return evidence


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--upgrade",
        action="store_true",
        help="temporarily upgrade S01E02 to Bluray, then restore the Web profile and file",
    )
    arguments = parser.parse_args()
    wait_for("Solarr", lambda: SOLARR.request("GET", "/api/v1/health"), timeout=120)
    recovered = recover_interrupted_upgrade()
    evidence = {
        "integrations": verify_integrations(),
        "metadata": verify_metadata(),
    }
    if recovered is not None:
        evidence["recovered_upgrade"] = recovered
    seeded = seed_library()
    evidence["acquisitions"] = verify_acquisitions(seeded, upgrade=arguments.upgrade)
    print(json.dumps(evidence, indent=2, sort_keys=True))
    print(
        "lab verify: PASS — metadata, Prowlarr, torrent, Usenet, import, media, hash and hardlink"
    )
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (LabFailure, URLError, OSError) as error:
        print(f"lab verify: FAIL — {error}", file=sys.stderr)
        raise SystemExit(1) from None

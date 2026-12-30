"""A season pack may be taken for some of its episodes (ADR-0085).

Sonarr ``develop`` (read 2026-12-26), ``UpgradeDiskSpecification``: a missing
episode counts as upgradable, and *Season Pack Upgrade* (All, Threshold, Any)
says how much of the pack has to be. Import keeps each better present file.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from solarr.api.app import create_app
from solarr.files.records import ItemFile
from solarr.policy.season_packs import PackUpgradeMode, PackUpgradeRule, SeasonPackSettings
from solarr.quality.definitions import QualityGroup, QualityProfile
from solarr.queue import AcquisitionState, RejectionCategory

from . import test_rss_sync as rss
from .test_acquisition import Pipeline, Seams
from .test_pack_import import _KEYS, SHOW, _complete, _episodes, _grab, _paths, _pipeline

HEADERS = {"X-Api-Key": "api-secret"}
ALL = PackUpgradeRule()
ANY = PackUpgradeRule(PackUpgradeMode.ANY)


def _share(percent: int) -> PackUpgradeRule:
    return PackUpgradeRule(PackUpgradeMode.THRESHOLD, percent)


def _present(pipeline: Pipeline, folder: Path, *numbers: int) -> dict[str, Path]:
    """Better files than the pack's for these episodes, on disk and recorded."""

    folder.mkdir(exist_ok=True)
    kept: dict[str, Path] = {}
    for number in numbers:
        path = folder / f"e{number:02d} uhd.mkv"
        path.write_bytes(b"uhd %d" % number)
        kept[f"s01e{number:02d}"] = path
        pipeline.files.record(ItemFile(None, SHOW, f"s01e{number:02d}", str(path), "bluray-2160p"))
    return kept


@pytest.mark.parametrize(
    ("rule", "present", "requirement"),
    [
        (ALL, (), None),
        (ALL, (1, 2, 3), "all are required"),
        (ALL, tuple(range(1, 11)), "all are required"),
        (_share(70), (), None),
        (_share(70), (1, 2, 3), None),
        (_share(71), (1, 2, 3), "71% are required"),
        (_share(1), tuple(range(1, 11)), "1% are required"),
        (ANY, (), None),
        (ANY, (1, 2, 3), None),
        (ANY, tuple(range(1, 10)), None),
        (ANY, tuple(range(1, 11)), "at least one is required"),
    ],
)
def test_each_rule_decides_by_how_many_episodes_a_pack_improves(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    rule: PackUpgradeRule,
    present: tuple[int, ...],
    requirement: str | None,
) -> None:
    pipeline, _events = _pipeline(tmp_path, seams=Seams(pack_rule=lambda: rule))
    kept = _present(pipeline, tmp_path / "old", *present)

    record = pipeline.service.start(SHOW, _KEYS)

    if requirement is not None:
        assert record.state is AcquisitionState.FAILED
        [rejection] = record.rejections
        assert rejection.category is RejectionCategory.NOT_UPGRADE
        assert rejection.reason.startswith(
            f"the pack would add or improve {10 - len(present)} of its 10 episodes, "
            f"and {requirement}: "
        )
        return
    assert record.state is AcquisitionState.GRABBED, record.rejections
    _complete(pipeline, monkeypatch, _episodes(*range(1, 11)))
    imported = pipeline.imports.import_completed(record.id)
    assert imported.state is AcquisitionState.IMPORTED
    paths = _paths(pipeline)
    assert sorted(paths) == list(_KEYS)
    # Every better file is still the episode's, and every other is the pack's.
    assert {key: paths[key] for key in kept} == {key: str(path) for key, path in kept.items()}
    assert all(path.read_bytes().startswith(b"uhd") for path in kept.values())
    assert len(imported.files) == 10 - len(kept)


def test_a_worse_present_file_counts_as_improved_and_is_replaced(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pipeline, _events = _pipeline(tmp_path, seams=Seams(pack_rule=lambda: _share(90)))
    kept = _present(pipeline, tmp_path / "old", 1)
    pipeline.files.record(ItemFile(None, SHOW, "s01e02", "/tv/e02.mkv", "hdtv-720p"))

    # Nine of ten: eight missing and the HDTV file.
    record = _grab(pipeline)
    _complete(pipeline, monkeypatch, _episodes(*range(1, 11)))
    pipeline.imports.import_completed(record.id)

    paths = _paths(pipeline)
    assert paths["s01e01"] == str(kept["s01e01"])
    assert paths["s01e02"].endswith("Pack Show - S01E02.mkv")


def test_a_file_shared_by_two_episodes_counts_as_two(tmp_path: Path) -> None:
    pipeline, _events = _pipeline(tmp_path, seams=Seams(pack_rule=lambda: _share(90)))
    for key in ("s01e01", "s01e02"):
        pipeline.files.record(ItemFile(None, SHOW, key, "/tv/e01e02.mkv", "bluray-2160p"))

    [rejection] = pipeline.service.start(SHOW, _KEYS).rejections

    assert rejection.reason.startswith("the pack would add or improve 8 of its 10 episodes")


def test_keeping_a_file_neither_fails_the_acquisition_nor_blocks_the_release(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    blocked: list[object] = []
    pipeline, _events = _pipeline(
        tmp_path, seams=Seams(pack_rule=lambda: ANY, block_release=blocked.append)
    )
    _present(pipeline, tmp_path / "old", *range(1, 10))
    record = _grab(pipeline)
    _complete(pipeline, monkeypatch, _episodes(*range(1, 11)))

    imported = pipeline.imports.import_completed(record.id)

    assert imported.state is AcquisitionState.IMPORTED
    assert len(imported.files) == 1
    assert blocked == []


def test_import_keeps_a_better_file_the_profile_does_not_list(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The profile cannot grade it, so a pack taken for the others would replace it."""

    pipeline, _events = _pipeline(tmp_path, seams=Seams(pack_rule=lambda: ANY))
    pipeline.profiles.add(
        QualityProfile(
            None,
            "hd",
            "HD",
            (QualityGroup(("webdl-1080p",)), QualityGroup(("bluray-1080p",))),
            cutoff="bluray-1080p",
        )
    )
    pipeline.profiles.assign(SHOW, "hd")
    kept = _present(pipeline, tmp_path / "old", 1)
    # Not listed either, but worse than the pack: still replaced.
    pipeline.files.record(ItemFile(None, SHOW, "s01e02", "/tv/e02.mkv", "hdtv-720p"))
    record = _grab(pipeline)
    _complete(pipeline, monkeypatch, _episodes(*range(1, 11)))

    imported = pipeline.imports.import_completed(record.id)

    assert imported.state is AcquisitionState.IMPORTED
    assert "existing quality Bluray-2160p, new quality Bluray-1080p" in imported.message
    paths = _paths(pipeline)
    assert paths["s01e01"] == str(kept["s01e01"])
    assert paths["s01e02"].endswith("Pack Show - S01E02.mkv")


def test_a_pack_that_lacked_an_episode_is_not_grabbed_for_it_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pipeline, _events = _pipeline(tmp_path, seams=Seams(pack_rule=lambda: ANY))
    record = _grab(pipeline)
    _complete(pipeline, monkeypatch, _episodes(*range(1, 10)))
    assert pipeline.imports.import_completed(record.id).state is AcquisitionState.IMPORTED
    assert "s01e10" not in _paths(pipeline)

    again = pipeline.service.start(SHOW, ("s01e09", "s01e10"))

    assert again.state is AcquisitionState.FAILED
    assert [rejection.reason for rejection in again.rejections] == [
        (
            "this pack was already imported; it would now add or improve 1 of its 10 episodes, "
            "so it is only grabbed again by hand"
        )
    ]
    # Clearing the finished entry from the queue does not forget the import.
    pipeline.acquisitions.remove(record.id)
    assert pipeline.service.start(SHOW, ("s01e09", "s01e10")).state is AcquisitionState.FAILED
    # Once none of its files are left, the same pack is wanted again.
    for key in _paths(pipeline):
        pipeline.files.forget(SHOW, key)
    assert _grab(pipeline).release is not None


def _no_upgrades(pipeline: Pipeline) -> None:
    current = pipeline.profiles.policy(SHOW).profile
    pipeline.profiles.add(replace(current, id=None, key="keep", name="Keep", upgrade_allowed=False))
    pipeline.profiles.assign(SHOW, "keep")


def test_a_profile_without_upgrades_refuses_a_pack_that_would_replace_a_worse_file(
    tmp_path: Path,
) -> None:
    pipeline, _events = _pipeline(tmp_path, seams=Seams(pack_rule=lambda: ANY))
    _no_upgrades(pipeline)
    pipeline.files.record(ItemFile(None, SHOW, "s01e01", "/tv/e01.mkv", "hdtv-720p"))

    [rejection] = pipeline.service.start(SHOW, _KEYS).rejections

    assert rejection.reason == (
        "the pack would add or improve 9 of its 10 episodes, but profile 'Keep' does not "
        "allow upgrading the present HDTV-720p file"
    )


def test_a_profile_without_upgrades_takes_a_pack_beside_better_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pipeline, _events = _pipeline(tmp_path, seams=Seams(pack_rule=lambda: ANY))
    _no_upgrades(pipeline)
    kept = _present(pipeline, tmp_path / "old", 1)
    record = _grab(pipeline)
    _complete(pipeline, monkeypatch, _episodes(*range(1, 11)))

    pipeline.imports.import_completed(record.id)

    paths = _paths(pipeline)
    assert len(paths) == 10 and paths["s01e01"] == str(kept["s01e01"])


@pytest.mark.parametrize(("group", "accepted"), [("OTHER", False), ("GRP", True)])
def test_a_repack_pack_replaces_only_its_own_groups_files(
    tmp_path: Path, group: str, accepted: bool
) -> None:
    pipeline, _events = _pipeline(
        tmp_path,
        "Pack.Show.S01.REPACK.1080p.BluRay.x264-GRP",
        seams=Seams(pack_rule=lambda: ANY),
    )
    title = f"Pack.Show.S01E01.1080p.BluRay.x264-{group}"
    pipeline.files.record(
        ItemFile(None, SHOW, "s01e01", "/tv/e01.mkv", "bluray-1080p", release_title=title)
    )

    record = pipeline.service.start(SHOW, _KEYS)

    assert (record.state is AcquisitionState.GRABBED) is accepted
    if not accepted:
        assert "but this repack is by GRP, not OTHER" in record.rejections[0].reason


def test_rss_sync_takes_no_proper_pack_over_an_old_file(tmp_path: Path) -> None:
    proper = "Show.Name.S01.PROPER.1080p.WEB-DL.x264-PACK"
    for age, grabbed in ((30, False), (1, True)):
        host = rss.build(tmp_path / str(age), {"feed": proper}, pack_rule=lambda: ANY)
        host.files.record(
            ItemFile(
                None,
                rss.SHOW,
                "s01e01",
                "/library/e1.mkv",
                "webdl-1080p",
                added=datetime.now(UTC) - timedelta(days=age),
            )
        )
        host.sync.run()
        assert bool(host.grabbed()) is grabbed


def test_a_release_of_numbered_episodes_still_has_to_improve_each(tmp_path: Path) -> None:
    """Upstream's setting is for a full season; one file cannot be kept in part."""

    pipeline, _events = _pipeline(
        tmp_path, "Pack.Show.S01E01E02.1080p.BluRay.x264-GRP", seams=Seams(pack_rule=lambda: ANY)
    )
    _present(pipeline, tmp_path / "old", 1)

    [rejection] = pipeline.service.start(SHOW, ("s01e01", "s01e02")).rejections

    assert rejection.reason == (
        "Bluray-1080p scoring 0 does not improve on the present Bluray-2160p scoring 0"
    )


@pytest.mark.parametrize(
    ("rule", "grabbed"), [(ALL, False), (_share(50), True), (_share(51), False), (ANY, True)]
)
def test_rss_sync_takes_a_pack_for_a_missing_episode_as_the_rule_says(
    tmp_path: Path, rule: PackUpgradeRule, grabbed: bool
) -> None:
    host = rss.build(tmp_path, {"feed": rss.SEASON}, pack_rule=lambda: rule)
    host.files.record(
        ItemFile(
            None,
            rss.SHOW,
            "s01e01",
            "/library/e1.mkv",
            "bluray-2160p",
            added=datetime.now(UTC),
        )
    )

    host.sync.run()

    expected = [(rss.SHOW, ("s01e01", "s01e02"), rss.SEASON, "feed")] if grabbed else []
    assert host.grabbed() == expected


class _Values:
    def __init__(self) -> None:
        self.saved: dict[str, str] = {}

    def get(self, key: str) -> str | None:
        return self.saved.get(key)

    def set(self, key: str, value: str) -> None:
        self.saved[key] = value


def test_an_unsaved_or_unreadable_rule_is_upstreams_default() -> None:
    values = _Values()
    settings = SeasonPackSettings(values)
    assert settings.current() == PackUpgradeRule(PackUpgradeMode.ALL, 100)

    values.saved.update({"season_packs.upgrade": "most", "season_packs.threshold": "0"})
    assert settings.current() == PackUpgradeRule(PackUpgradeMode.ALL, 100)

    assert settings.update(_share(60)) == settings.current() == _share(60)
    with pytest.raises(ValueError, match="between 1 and 100"):
        settings.update(replace(ANY, threshold=0))
    assert settings.current() == _share(60)


def test_the_native_api_reads_and_saves_the_rule(tmp_path: Path) -> None:
    route = "/api/v1/settings/season-packs"
    with TestClient(create_app(tmp_path / "library.db", "api-secret")) as client:
        before = client.get(route, headers=HEADERS)
        saved = client.put(route, headers=HEADERS, json={"upgrade": "threshold", "threshold": 60})
        refused = [
            client.put(route, headers=HEADERS, json=body).status_code
            for body in (
                {"upgrade": "threshold", "threshold": 0},
                {"upgrade": "threshold", "threshold": 101},
                {"upgrade": "most", "threshold": 60},
            )
        ]
        reread = client.get(route, headers=HEADERS)

    assert before.json() == {"upgrade": "all", "threshold": 100}
    assert saved.json() == reread.json() == {"upgrade": "threshold", "threshold": 60}
    assert refused == [422, 422, 422]

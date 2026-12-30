"""The host's root folder and profile for requested titles, per media type."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass, replace
from pathlib import Path

import pytest

from solarr.quality.definitions import AUDIOBOOK_DOMAIN, VIDEO_DOMAIN, QualityCatalog
from solarr.requests.settings import RequestDefaults, RequestDefaultSettings
from solarr.storage.database import create_library_engine, migrate
from solarr.storage.folders import RootFolder, RootFolderStore
from solarr.storage.host_settings import HostSettingsStore
from solarr.storage.quality import QualityProfileStore


@dataclass(frozen=True)
class Host:
    settings: RequestDefaultSettings
    folders: RootFolderStore
    profiles: QualityProfileStore
    folder: str


@pytest.fixture
def host(tmp_path: Path) -> Iterator[Host]:
    database = tmp_path / "library.db"
    migrate(database)
    engine = create_library_engine(database)
    folders = RootFolderStore(engine)
    profiles = QualityProfileStore(engine)
    catalog = QualityCatalog.default()
    for domain, key in ((VIDEO_DOMAIN, "video-any"), (AUDIOBOOK_DOMAIN, "audio-any")):
        profiles.add(replace(catalog.default_profile(domain), key=key))
    folder = folders.add(RootFolder(None, str(tmp_path / "films"))).key
    settings = RequestDefaultSettings(
        HostSettingsStore(engine),
        folders,
        profiles,
        {"movie": VIDEO_DOMAIN, "series": VIDEO_DOMAIN, "audiobook": AUDIOBOOK_DOMAIN},
        {"series": ("anime",)},
    )
    yield Host(settings, folders, profiles, folder)
    engine.dispose()


def test_defaults_are_unset_until_both_exist(host: Host) -> None:
    settings = host.settings
    assert settings.get("movie") is None
    assert settings.stored() == {
        "movie": (None, None),
        "series": (None, None),
        "audiobook": (None, None),
    }

    settings.set("movie", root_folder_key=host.folder, profile_key=None)
    assert settings.get("movie") is None
    assert settings.stored()["movie"] == (host.folder, None)

    settings.set("movie", root_folder_key=None, profile_key="video-any")
    assert settings.get("movie") is None

    settings.set("movie", root_folder_key=host.folder, profile_key="video-any")
    assert settings.get("movie") == RequestDefaults(host.folder, "video-any")
    assert settings.get("audiobook") is None

    settings.set("movie", root_folder_key=None, profile_key=None)
    assert settings.get("movie") is None
    assert settings.stored()["movie"] == (None, None)


def test_a_deleted_folder_or_profile_unsets_the_defaults(host: Host) -> None:
    host.settings.set("movie", root_folder_key=host.folder, profile_key="video-any")

    host.folders.remove(host.folder)
    assert host.settings.get("movie") is None
    assert host.settings.stored()["movie"] == (host.folder, "video-any")

    host.folders.add(RootFolder(None, host.folder))
    assert host.settings.get("movie") is not None
    host.profiles.remove("video-any")
    assert host.settings.get("movie") is None


def test_what_cannot_be_used_is_refused_and_saves_nothing(host: Host) -> None:
    settings = host.settings

    with pytest.raises(ValueError, match="domain"):
        settings.set("movie", root_folder_key=host.folder, profile_key="audio-any")
    with pytest.raises(LookupError):
        settings.set("movie", root_folder_key=host.folder, profile_key="gone")
    with pytest.raises(LookupError):
        settings.set("movie", root_folder_key="/nowhere", profile_key="video-any")
    with pytest.raises(LookupError):
        settings.set("podcast", root_folder_key=None, profile_key=None)
    with pytest.raises(LookupError):
        settings.get("podcast")

    assert settings.stored()["movie"] == (None, None)


def test_a_profile_that_changed_domain_unsets_the_defaults(host: Host) -> None:
    host.settings.set("movie", root_folder_key=host.folder, profile_key="video-any")

    host.profiles.remove("video-any")
    audio = QualityCatalog.default().default_profile(AUDIOBOOK_DOMAIN)
    host.profiles.add(replace(audio, key="video-any"))

    assert host.settings.get("movie") is None


def test_a_variant_falls_back_to_its_types_pair_one_choice_at_a_time(
    host: Host, tmp_path: Path
) -> None:
    settings = host.settings
    anime = host.folders.add(RootFolder(None, str(tmp_path / "anime"))).key
    host.profiles.add(replace(host.profiles.get("video-any"), key="anime-any"))
    assert settings.variants("series") == {"anime": (None, None)}
    assert settings.variants("movie") == {}

    # A variant alone sets nothing up.
    settings.set("series", variant="anime", root_folder_key=anime, profile_key="anime-any")
    assert settings.get("series", "anime") is None
    assert settings.stored()["series"] == (None, None)

    settings.set("series", root_folder_key=host.folder, profile_key="video-any")
    assert settings.get("series", "anime") == RequestDefaults(anime, "anime-any")
    assert settings.get("series") == RequestDefaults(host.folder, "video-any")

    settings.set("series", variant="anime", root_folder_key=anime, profile_key=None)
    assert settings.get("series", "anime") == RequestDefaults(anime, "video-any")
    settings.set("series", variant="anime", root_folder_key=None, profile_key="anime-any")
    assert settings.get("series", "anime") == RequestDefaults(host.folder, "anime-any")

    settings.set("series", variant="anime", root_folder_key=anime, profile_key="anime-any")
    host.folders.remove(anime)
    assert settings.get("series", "anime") == RequestDefaults(host.folder, "anime-any")
    assert settings.variants("series") == {"anime": (anime, "anime-any")}
    host.profiles.remove("anime-any")
    host.profiles.add(
        replace(QualityCatalog.default().default_profile(AUDIOBOOK_DOMAIN), key="anime-any")
    )
    assert settings.get("series", "anime") == RequestDefaults(host.folder, "video-any")


def test_an_unknown_variant_is_refused(host: Host) -> None:
    for kind, variant in (("series", "cartoon"), ("movie", "anime")):
        with pytest.raises(LookupError):
            host.settings.set(kind, variant=variant, root_folder_key=None, profile_key=None)
        with pytest.raises(LookupError):
            host.settings.get(kind, variant)

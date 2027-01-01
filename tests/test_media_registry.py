"""Tests for internal MediaTypeRegistry and LibraryStore adapter registration."""

from __future__ import annotations

import subprocess
import sys
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import cast

import pytest

from solarr.acquisition.contract import HostMediaModule
from solarr.library.discovery import KindBinding, MetadataAdd
from solarr.library.media_types import MediaTypeDescriptor, MediaTypeRegistry, RequestDefault
from solarr.library.writes import RefreshOutcome
from solarr.media import (
    AUDIOBOOK_NAMING,
    DEFAULT_AUDIOBOOK_READER,
    DEFAULT_VIDEO_READER,
    MOVIE_NAMING,
    TV_NAMING,
    AudiobookModule,
    LibraryTarget,
    MovieModule,
    TvModule,
)
from solarr.storage.database import LibraryStore, migrate
from solarr_plugin_api import MetadataKind, MetadataResult


def _noop_add(
    result: MetadataResult,
    *,
    owner: str,
    provider_instance_key: str,
    refreshed: datetime,
    root_folder_key: str,
    profile_key: str,
    path: str,
    monitored: bool = True,
    item_monitoring: bool | dict[str, bool] = True,
) -> object:
    raise AssertionError("not called in unit test")


def _noop_remove(_target: LibraryTarget) -> None:
    pass


def _noop_refresh(*_args: object, **_kwargs: object) -> RefreshOutcome:
    return RefreshOutcome(LibraryTarget("movie", "k"), "Title", 0, 0)


def _noop_availability(_target: LibraryTarget, _value: str) -> None:
    pass


def _descriptor(
    owner: str,
    *,
    presentation_kind: str = "movie",
    quality_domain: str = "video",
    metadata_kind: MetadataKind = MetadataKind.MOVIE,
    build_module: Callable[[str | None], HostMediaModule] | None = None,
    availability_write: Callable[[LibraryTarget, str], None] | None = None,
) -> MediaTypeDescriptor:
    naming = MOVIE_NAMING if owner == "movie" else TV_NAMING
    feed_categories = (2000,) if owner == "movie" else (5000,)

    def default_builder(_key: str | None = None) -> HostMediaModule:
        return MovieModule(owner, ()) if owner == "movie" else TvModule(owner, ())

    return MediaTypeDescriptor(
        owner=owner,
        presentation_kind=presentation_kind,
        quality_domain=quality_domain,
        reader=DEFAULT_VIDEO_READER,
        naming=naming,
        feed_categories=feed_categories,
        metadata_kind=metadata_kind,
        build_module=default_builder if build_module is None else build_module,
        discovery=KindBinding(owner, cast(MetadataAdd, _noop_add)),
        remove_target=_noop_remove,
        refresh_target=_noop_refresh,
        request_default=RequestDefault(True, 1),
        request_word=owner,
        availability_write=availability_write,
    )


def test_registry_rejects_duplicate_or_blank_owners() -> None:
    movie = _descriptor("movie")
    with pytest.raises(ValueError, match="duplicate"):
        MediaTypeRegistry((movie, _descriptor("movie")))

    with pytest.raises(ValueError, match="owner"):
        MediaTypeRegistry((_descriptor(" "),))

    with pytest.raises(ValueError, match="owner"):
        MediaTypeRegistry((_descriptor(""),))


def test_registry_rejects_quality_domain_reader_domain_mismatch() -> None:
    with pytest.raises(ValueError, match="quality_domain"):
        MediaTypeRegistry((_descriptor("movie", quality_domain="audiobook"),))


def test_registry_exposes_all_host_composition_maps() -> None:
    movie = _descriptor(
        "movie",
        presentation_kind="movie",
        quality_domain="video",
        metadata_kind=MetadataKind.MOVIE,
        availability_write=_noop_availability,
    )
    tv = _descriptor(
        "tv",
        presentation_kind="series",
        quality_domain="video",
        metadata_kind=MetadataKind.SERIES,
        availability_write=None,
    )
    registry = MediaTypeRegistry((movie, tv))

    assert registry.owners == ("movie", "tv")
    assert registry.descriptors == (movie, tv)
    assert registry.get("movie") is movie
    assert registry.get("tv") is tv
    with pytest.raises(LookupError):
        registry.get("unknown")

    assert registry.domain_for("movie") == "video"
    assert registry.domain_for("tv") == "video"
    with pytest.raises(LookupError):
        registry.domain_for("unknown")

    assert registry.naming_schemes() == {"movie": MOVIE_NAMING, "tv": TV_NAMING}
    assert registry.discovery_bindings() == {
        MetadataKind.MOVIE: movie.discovery,
        MetadataKind.SERIES: tv.discovery,
    }
    assert registry.removers() == {"movie": _noop_remove, "tv": _noop_remove}
    assert registry.refreshers() == {"movie": _noop_refresh, "tv": _noop_refresh}
    assert registry.availability_writes() == {"movie": _noop_availability}


def test_registry_module_for_passes_target_key_to_builder() -> None:
    calls: list[str | None] = []
    built = MovieModule("movie", ())

    def build_movie(key: str | None = None) -> HostMediaModule:
        calls.append(key)
        return built

    registry = MediaTypeRegistry(
        (
            _descriptor("movie", build_module=build_movie),
            _descriptor("tv", presentation_kind="series", metadata_kind=MetadataKind.SERIES),
        )
    )

    assert registry.module_for("movie", key="k1") is built
    assert calls == ["k1"]
    assert registry.module_for("unknown") is None

    all_modules = registry.modules()
    assert len(all_modules) == 2
    assert all_modules[0] is built
    assert isinstance(all_modules[1], TvModule)
    assert calls == ["k1", None]


def test_library_store_loads_registered_owner_module_without_kind_branch(tmp_path: Path) -> None:
    database = tmp_path / "solarr.db"
    migrate(database)
    store = LibraryStore(database)
    try:
        movie_mod = store.module("movie", {})
        tv_mod = store.module("tv", {})
        assert isinstance(movie_mod, MovieModule)
        assert isinstance(tv_mod, TvModule)
        with pytest.raises(LookupError):
            store.module("unknown", {})
    finally:
        store.close()


def test_cover_aspect_defaults_to_poster_and_audiobook_is_square() -> None:
    movie = _descriptor("movie")
    tv = _descriptor("tv", presentation_kind="series", metadata_kind=MetadataKind.SERIES)
    audiobook = MediaTypeDescriptor(
        owner="audiobook",
        presentation_kind="audiobook",
        quality_domain="audiobook",
        reader=DEFAULT_AUDIOBOOK_READER,
        naming=AUDIOBOOK_NAMING,
        feed_categories=(3030,),
        metadata_kind=MetadataKind.AUDIOBOOK,
        build_module=lambda _key=None: AudiobookModule("audiobook", ()),
        discovery=KindBinding("audiobook", cast(MetadataAdd, _noop_add)),
        remove_target=_noop_remove,
        refresh_target=_noop_refresh,
        request_default=RequestDefault(False, 5),
        request_word="Audiobook",
        cover_aspect="square",
    )
    registry = MediaTypeRegistry((movie, tv, audiobook))

    assert movie.cover_aspect == "poster"
    assert tv.cover_aspect == "poster"
    assert audiobook.cover_aspect == "square"
    assert registry.cover_aspect_for_kind("movie") == "poster"
    assert registry.cover_aspect_for_kind("series") == "poster"
    assert registry.cover_aspect_for_kind("audiobook") == "square"
    assert registry.cover_aspect_for_kind("unknown_historical") == "poster"


def test_importing_discovery_and_media_types_has_no_circular_import() -> None:
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            (
                "import solarr.library.discovery; "
                "import solarr.library.writes; "
                "import solarr.library.media_types; "
                "assert hasattr(solarr.library.media_types, 'MediaTypeRegistry')"
            ),
        ],
        check=False,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr

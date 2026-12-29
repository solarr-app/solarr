"""Which files of a finished transfer are the release's videos: not samples,
not archives, nothing else a fake release carries.
"""

from __future__ import annotations

import os
import re
import stat
from collections.abc import Collection, Sequence
from pathlib import Path

from solarr.media_info import VIDEO_SUFFIXES

# Files that are known never to be the video: executables, scripts and links
# (what fake releases carry), archives (Solarr never extracts), and the text,
# subtitle, image and verification files beside a release. A finished transfer
# made only of these, or of these plus samples, can never import, so its
# release is blocklisted. An unknown suffix is not evidence either way.
_NON_VIDEO_SUFFIXES = frozenset(
    {
        # executables, scripts and links
        ".apk", ".app", ".bat", ".cmd", ".com", ".cpl", ".dll", ".dmg", ".exe",
        ".hta", ".jar", ".js", ".jse", ".lnk", ".msi", ".pif", ".ps1", ".reg",
        ".scr", ".sh", ".url", ".vb", ".vbe", ".vbs", ".wsf", ".wsh",
        # archives
        ".7z", ".ace", ".arj", ".bz2", ".cab", ".gz", ".rar", ".tar", ".tgz",
        ".xz", ".zip", ".zipx",
        # text, subtitles, images, verification
        ".ass", ".bmp", ".gif", ".htm", ".html", ".idx", ".jpeg", ".jpg",
        ".md5", ".nfo", ".nzb", ".par2", ".pdf", ".png", ".sfv", ".srr", ".srt",
        ".ssa", ".sub", ".torrent", ".txt", ".vtt", ".webp",
    }
)  # fmt: skip
# Further files beside a release, an audiobook's among them. Only a broken link is
# judged by these: they are no evidence that a release is fake.
_COMPANION_SUFFIXES = frozenset(
    {".cue", ".epub", ".json", ".log", ".m3u", ".m3u8", ".mobi", ".opf", ".tif", ".tiff", ".xml"}
)
# Multi-part archive volumes: .r00-.r999 and .z01. A bare three-digit suffix
# (.001-.999) is a volume only when a .rar, .zip or .001 of the same stem sits
# in the same folder; a lone .001 is the first split part itself.
# Otherwise (a raw .264 stream, say) it is unknown.
_ARCHIVE_PART_RE = re.compile(r"^\.(?:r\d{2,3}|z\d{2})$", re.IGNORECASE)
_NUMBERED_PART_RE = re.compile(r"^\.\d{3}$")
_ARCHIVE_SET_SUFFIXES = frozenset({".rar", ".zip", ".001"})
_SAMPLE_RE = re.compile(r"(?<![a-z0-9])sample(?![a-z0-9])", re.IGNORECASE)
# A video in a ``sample``/``samples`` folder inside the transfer is a sample
# whatever its size (upstream DiskScanService's extras folder rule). A
# folder that only contains the word ("Sample (2019)") is not one.
_SAMPLE_FOLDERS = frozenset({"sample", "samples"})
# A stem ending ``-sample``, ``.sample`` or ``_sample`` is the scene sample
# convention, but also a title ("Show.S01E01.The.Sample") or a release group
# ("x264-SAMPLE"). It marks a sample only below this size, and never on its
# own blocks a release.
_SAMPLE_STEM_RE = re.compile(r"[-._]sample$", re.IGNORECASE)
_STEM_SAMPLE_MAX_BYTES = 200 * 1024 * 1024


def _archive_sets(paths: Sequence[Path]) -> frozenset[tuple[Path, str]]:
    """The (folder, stem) of every archive that numbered volumes can belong to."""

    return frozenset(
        (path.parent, path.stem.lower())
        for path in paths
        if path.suffix.lower() in _ARCHIVE_SET_SUFFIXES
    )


def _known_non_video(path: Path, archive_sets: frozenset[tuple[Path, str]]) -> bool:
    suffix = path.suffix.lower()
    return (
        suffix in _NON_VIDEO_SUFFIXES
        or _ARCHIVE_PART_RE.match(suffix) is not None
        or (
            _NUMBERED_PART_RE.match(suffix) is not None
            and (path.parent, path.stem.lower()) in archive_sets
        )
    )


def _named_sample(path: Path) -> bool:
    return any(_SAMPLE_RE.search(name) is not None for name in (path.stem, path.parent.name))


def transfer_root(paths: Sequence[Path]) -> Path | None:
    """The deepest folder holding every file of a transfer.

    The client reports only absolute file paths, so this is the closest stand-in
    for the transfer's own folder: folders above it belong to the client, not
    the release, and never mark a sample. When every file sits in one sample
    folder, that folder is the root and does not count either (ADR-0046).
    """

    try:
        return Path(os.path.commonpath([path.parent for path in paths])) if paths else None
    except ValueError:
        return None


def _in_sample_folder(path: Path, root: Path | None) -> bool:
    if root is None or not path.parent.is_relative_to(root):
        return False
    return any(folder.lower() in _SAMPLE_FOLDERS for folder in path.parent.relative_to(root).parts)


def _is_regular_file(path: Path) -> bool:
    try:
        return stat.S_ISREG(os.lstat(path).st_mode)
    except OSError:
        return False


def _size(path: Path) -> int | None:
    try:
        info = os.lstat(path)
    except OSError:
        return None
    return info.st_size if stat.S_ISREG(info.st_mode) else None


def _samples(
    paths: Sequence[Path], videos: Sequence[Path]
) -> tuple[frozenset[Path], frozenset[Path]]:
    """Videos that are a release's sample, and those only their stem calls one.

    A video in a ``sample``/``samples`` folder within the transfer is a sample
    whatever its size. A video named so (its file or its folder says
    ``sample``) and smaller than the largest file not so named is one too.
    Both are evidence enough to block a release with nothing else to import.
    A video whose stem ends ``-sample``, ``.sample`` or ``_sample`` and that is
    small is not imported either, but that name is also a title's or a group's,
    so it alone proves nothing: those are returned second. A file the host cannot
    see is never judged a sample: that is a visibility problem, not a release
    fact.
    """

    root = transfer_root(paths)
    sized = {video: size for video in videos if (size := _size(video)) is not None}
    largest = max(
        (
            size
            for path in paths
            if not _named_sample(path)
            and not _in_sample_folder(path, root)
            and (size := _size(path)) is not None
        ),
        default=None,
    )
    proven = frozenset(
        video
        for video, size in sized.items()
        if _in_sample_folder(video, root)
        or (_named_sample(video) and largest is not None and size < largest)
    )
    by_stem = frozenset(
        video
        for video, size in sized.items()
        if _SAMPLE_STEM_RE.search(video.stem) is not None and size < _STEM_SAMPLE_MAX_BYTES
    )
    return proven | by_stem, by_stem - proven


def non_sample_videos(paths: Sequence[Path]) -> list[Path]:
    """The videos among ``paths`` that are not a release's sample."""

    named = [path for path in paths if path.suffix.lower() in VIDEO_SUFFIXES]
    samples, _unproven = _samples(paths, named)
    return [path for path in named if path not in samples]


def visible_videos(paths: Sequence[Path]) -> list[Path]:
    """The videos among ``paths``, samples aside, that are there for this host."""

    return [path for path in non_sample_videos(paths) if _is_regular_file(path)]


def content_files(files: Sequence[str]) -> list[Path]:
    """The videos of a finished transfer an import may place: no samples, all visible.

    Raises :class:`NothingToImport` for a transfer without one,
    :class:`TransferNotVisible` when the host sees none of them where the
    client says they are, and :class:`TransferLinked` when all of them are
    links.
    """

    paths = [Path(name) for name in files]
    named = [path for path in paths if path.suffix.lower() in VIDEO_SUFFIXES]
    samples, unproven = _samples(paths, named)
    content = [path for path in named if path not in samples]
    if paths and not content:
        archive_sets = _archive_sets(paths)
        if all(path in samples or _known_non_video(path, archive_sets) for path in paths):
            if unproven:
                raise NothingToImport("completed transfer contains only a video named as a sample")
            raise NothingToImport(
                "completed transfer contains only a sample and no video file"
                if samples
                else "completed transfer contains no video file"
            )
        raise NothingToImport("completed transfer contains no recognised video file")
    candidates = [path for path in content if _is_regular_file(path)]
    if not candidates:
        if content and all(os.path.islink(path) for path in content):
            raise TransferLinked(content)
        raise TransferNotVisible(content or named)
    return candidates


def unfollowed_links(files: Sequence[str], suffixes: Collection[str]) -> list[Path]:
    """The transfer's links that stand, or may stand, for files of ``suffixes``.

    A link is never followed: it could name any file this host can read. One to
    a folder may stand for any number of files, and so may one whose target is
    missing, unless its name says it is something else (a cover, an ``.nfo``).
    """

    return [
        path
        for path in map(Path, files)
        # ``os.path`` throughout: a path this host may not look at is no error.
        if os.path.islink(path)
        and (
            path.suffix.lower() in suffixes
            or os.path.isdir(path)
            or not (
                os.path.exists(path)
                or path.suffix.lower() in _COMPANION_SUFFIXES
                or _known_non_video(path, frozenset())
            )
        )
    ]


def unseen_content(files: Sequence[str], suffixes: Collection[str]) -> list[Path]:
    """The transfer's files of ``suffixes`` that are not there for this host."""

    return [
        path
        for path in map(Path, files)
        if path.suffix.lower() in suffixes and not os.path.lexists(path)
    ]


class TransferNotVisible(ValueError):
    """The client names files to import that are not there for this host.

    The client's paths are valid only where it and the host see one folder under
    one path (ADR-0021 Decision 1). A missing folder is that mistake, and a
    folder without the files is one mounted elsewhere or emptied since, so the
    message says which and names it.
    """

    #: Whether the files are not there, as opposed to there and not usable.
    unseen = True

    def __init__(self, videos: Sequence[Path]) -> None:
        self.file = videos[0].name if videos else ""
        folder = transfer_root(videos)
        if folder is None:
            reason = "the download client does not say where it saved the files"
        elif folder.is_dir():
            reason = f"the folder {folder} does not hold {self.file} for this host"
        else:
            reason = (
                f"{folder} does not exist on this host; the download client saved it there, "
                "and both must see the folder under the same path"
            )
        super().__init__(reason)


class TransferLinked(TransferNotVisible):
    """The transfer's files are links, which are never followed."""

    unseen = False

    def __init__(self, links: Sequence[Path]) -> None:
        self.file = links[0].name
        said = "is a link, which is" if len(links) == 1 else "and others are links, which are"
        ValueError.__init__(self, f"{self.file} {said} never followed")


class NothingToImport(ValueError):
    """A finished transfer holds nothing an import may place as its items.

    Not a host visibility problem (a video name the host cannot see is that):
    the transfer itself has no usable file, as fake releases of executables
    or archives do, and every later attempt would fail the same way.
    """

"""Where a managed plugin comes from: a git address or a local folder.

Parses what a person typed, picks the version, and fetches exactly that version
into a folder of the caller's. Nothing is built or installed here.
"""

import hashlib
import os
import re
import shutil
import signal
import stat
import subprocess
from collections.abc import Generator, Mapping
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from time import monotonic
from urllib.parse import urlsplit

_LIST_SECONDS = 30.0
_CLONE_SECONDS = 120.0
_RELEASE_TAG = re.compile(r"v?([0-9]+)\.([0-9]+)\.([0-9]+)")
_COMMIT = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")
_REF = re.compile(r"[^-\s:~^?*\[\\][^\s:~^?*\[\\]*")
_FRAGMENT = "subdirectory="
# Set by git for its hooks; they would point a child at the caller's repository.
_REPOSITORY_VARIABLES = frozenset(
    {
        "GIT_ALTERNATE_OBJECT_DIRECTORIES",
        "GIT_COMMON_DIR",
        "GIT_DIR",
        "GIT_INDEX_FILE",
        "GIT_NAMESPACE",
        "GIT_OBJECT_DIRECTORY",
        "GIT_PREFIX",
        "GIT_SHALLOW_FILE",
        "GIT_WORK_TREE",
    }
)
_GENERATED = frozenset({"__pycache__", ".venv"})
_GENERATED_AT_TOP = frozenset({"build", "dist"})


class SourceError(ValueError):
    """The source is not acceptable or cannot be fetched."""


@dataclass(frozen=True, slots=True)
class Source:
    location: str  # https address without ref, or absolute path
    ref: str | None
    subdirectory: str | None

    @property
    def is_local(self) -> bool:
        return self.location.startswith("/")

    @property
    def address(self) -> str:
        """The source without its ref, as the plugin list records it; `parse_source` reads it."""
        if self.subdirectory is None:
            return self.location
        return f"{self.location}#{_FRAGMENT}{self.subdirectory}"


@dataclass(frozen=True, slots=True)
class Selected:
    identity: str  # git commit, or "sha256:<hex>" for a local folder
    tag: str | None  # None: no tag was used (a branch, a commit or a local folder)


def parse_source(text: str) -> Source:
    """Read `https://HOST/PATH[@REF][#subdirectory=PATH]` or an absolute local folder.

    The ref starts at the first `@` in the path, because refs may contain one.
    """
    if text.startswith("/"):
        if "\0" in text:
            raise SourceError("the folder's path contains a NUL character")
        return Source(str(Path(text)), None, None)
    if not text.startswith("https://"):
        raise SourceError("a source is an https:// git address or the absolute path of a folder")
    if not text.isprintable() or " " in text:
        raise SourceError("the address contains a space or an unprintable character")
    base, hash_mark, fragment = text.partition("#")
    _check_server(base)
    start = base.find("/", len("https://"))
    path, at, ref = base[start:].partition("@")
    if start < 0 or not path.strip("/"):
        raise SourceError("the address names no repository")
    if at and (not _REF.fullmatch(ref) or ".." in ref):
        raise SourceError("the text after @ is not a tag, branch or commit")
    return Source(
        location=base[:start] + path.rstrip("/"),
        ref=ref if at else None,
        subdirectory=_subdirectory(fragment) if hash_mark else None,
    )


def _check_server(address: str) -> None:
    """Refuse a bad host or credentials, without repeating the address in the message."""
    try:
        parts = urlsplit(address)
        valid = bool(parts.hostname) and parts.port != 0
    except ValueError:
        raise SourceError("the address has no valid host and port") from None
    if "@" in parts.netloc or "?" in address:
        raise SourceError("the address must not contain a user name, password, token or query")
    if not valid:
        raise SourceError("the address has no valid host and port")


def _subdirectory(fragment: str) -> str:
    path = PurePosixPath(fragment.removeprefix(_FRAGMENT))
    if (
        not fragment.startswith(_FRAGMENT)
        or not path.parts
        or path.is_absolute()
        or ".." in path.parts
        or "\\" in fragment
    ):
        raise SourceError("the text after # must be subdirectory=PATH, inside the repository")
    return str(path)


def child_environment(environment: Mapping[str, str]) -> dict[str, str]:
    """The environment for `git` and `uv`.

    It has no Solarr settings, no repository of a calling git hook, no prompts
    and no Python downloads.
    """
    kept = {
        name: value
        for name, value in environment.items()
        if not name.startswith("SOLARR_") and name not in _REPOSITORY_VARIABLES
    }
    return kept | {
        "GIT_ASKPASS": "",  # empty, not absent: also turns off every other askpass setting
        "GIT_TERMINAL_PROMPT": "0",
        "UV_PYTHON_DOWNLOADS": "never",
    }


def run_tool(
    command: list[str], environment: Mapping[str, str], *, seconds: float, cwd: Path | None = None
) -> subprocess.CompletedProcess[str]:
    """Run `git` or `uv` without any way to ask a person something.

    Raises OSError if it cannot be started and TimeoutExpired once everything
    it started has been stopped.
    """
    # A session of its own has no terminal to prompt on, and stops as a whole.
    with subprocess.Popen(
        command,
        cwd=cwd,
        env=child_environment(environment),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        encoding="utf-8",
        errors="replace",
        start_new_session=True,
    ) as process:
        try:
            output, problem = process.communicate(timeout=seconds)
        except BaseException:
            os.killpg(process.pid, signal.SIGKILL)
            raise
    return subprocess.CompletedProcess(command, process.returncode, output, problem)


def select(
    source: Source, environment: Mapping[str, str], *, deadline: float | None = None
) -> Selected:
    """The version to install: the ref, else the newest release tag, else the default branch.

    Reading a local folder stops with SourceError at `deadline` (a `monotonic` time).
    """
    if source.is_local:
        return Selected(_folder_identity(Path(source.location), deadline), None)
    refs = _remote_refs(source, environment)
    if source.ref is not None:
        return _select_ref(source, source.ref, refs)
    releases = [
        (tuple(int(part) for part in match.groups()), tag)
        for name in refs
        if (tag := name.removeprefix("refs/tags/")) != name
        and (match := _RELEASE_TAG.fullmatch(tag))
    ]
    if releases:
        _, tag = max(releases)
        return Selected(_tag_commit(refs, tag), tag)
    if "HEAD" not in refs:
        raise SourceError(f"{source.location} has no commits on its default branch")
    return Selected(refs["HEAD"], None)


def _select_ref(source: Source, ref: str, refs: Mapping[str, str]) -> Selected:
    if f"refs/tags/{ref}" in refs:
        return Selected(_tag_commit(refs, ref), ref)
    if f"refs/heads/{ref}" in refs:
        return Selected(refs[f"refs/heads/{ref}"], None)
    if _COMMIT.fullmatch(ref.lower()):
        return Selected(ref.lower(), None)
    raise SourceError(
        f"{source.location} has no tag or branch {ref!r}; write a commit with all its digits"
    )


def _tag_commit(refs: Mapping[str, str], tag: str) -> str:
    """An annotated tag is an object of its own; git lists its commit as `TAG^{}`."""
    name = f"refs/tags/{tag}"
    return refs.get(f"{name}^{{}}", refs[name])


def _remote_refs(source: Source, environment: Mapping[str, str]) -> dict[str, str]:
    listing = _git(
        ["ls-remote", "--", source.location],
        environment,
        location=source.location,
        seconds=_LIST_SECONDS,
    )
    refs: dict[str, str] = {}
    for line in listing.split("\n"):
        commit, _, name = line.partition("\t")
        if name:
            refs[name] = commit
    return refs


def fetch(
    source: Source,
    identity: str,
    destination: Path,
    environment: Mapping[str, str],
    *,
    seconds: float = _CLONE_SECONDS,
) -> Path:
    """Put the selected version in `destination`, new or empty; return the project's folder.

    Fetching may take `seconds`, and never more than two minutes.
    After a failure `destination` may hold part of the source.
    """
    deadline = monotonic() + min(seconds, _CLONE_SECONDS)
    if source.is_local:
        _copy_folder(Path(source.location), identity, destination, deadline)
        return destination
    if not _COMMIT.fullmatch(identity):
        raise SourceError(f"{identity!r} is not a git commit")
    # Full history and tags: some projects take their version from them.
    for arguments in (
        ["clone", "--quiet", "--no-checkout", "--", source.location, str(destination)],
        ["-C", str(destination), "checkout", "--quiet", "--detach", identity, "--"],
    ):
        _git(
            arguments,
            environment,
            location=source.location,
            seconds=max(0.0, deadline - monotonic()),
        )
    if source.subdirectory is None:
        return destination
    project = destination / source.subdirectory
    if not project.is_dir() or not project.resolve().is_relative_to(destination.resolve()):
        raise SourceError(f"{source.location} has no folder {source.subdirectory!r}")
    return project


def _git(
    arguments: list[str], environment: Mapping[str, str], *, location: str, seconds: float
) -> str:
    """Run git and return its output."""
    try:
        result = run_tool(["git", *arguments], environment, seconds=seconds)
    except FileNotFoundError:
        raise SourceError("git is not installed or not on PATH") from None
    except OSError as error:
        raise SourceError(f"git cannot be started: {error}") from error
    except subprocess.TimeoutExpired:
        raise SourceError(f"{location} did not answer within {seconds:g} s") from None
    if result.returncode:
        # A person's own git configuration may add credentials to the address.
        reason = re.sub(r"://[^/\s@]*@", "://", result.stderr.strip())
        raise SourceError(f"git could not read {location}: {reason}")
    return result.stdout


def _is_generated(relative: PurePosixPath) -> bool:
    return relative.name in _GENERATED or str(relative) in _GENERATED_AT_TOP


def _entries(root: Path, folder: Path) -> Generator[tuple[PurePosixPath, Path]]:
    """Every file and link that counts as the plugin's contents."""
    for path in sorted(folder.iterdir()):
        relative = PurePosixPath(path.relative_to(root))
        if path.name == ".git":
            continue
        if _is_generated(relative) and (path.is_dir() or path.is_symlink()):
            # Generated folders, also when linked elsewhere (a .venv often is).
            continue
        if path.is_dir() and not path.is_symlink():
            yield from _entries(root, path)
        else:
            yield relative, path


def _folder_identity(root: Path, deadline: float | None = None) -> str:
    """A hash over the names, contents and executable bits of a local folder."""
    digest = hashlib.sha256()
    try:
        if not root.is_dir():
            raise SourceError(f"{root} is not a folder")
        for relative, path in _entries(root, root):
            _check_deadline(root, deadline)
            kind, content = _content(root, relative, path)
            for part in (os.fsencode(relative), kind, content):
                digest.update(len(part).to_bytes(8, "big"))
                digest.update(part)
    except OSError as error:
        raise SourceError(f"{root} cannot be read: {error}") from error
    return f"sha256:{digest.hexdigest()}"


def _check_deadline(root: Path, deadline: float | None) -> None:
    if deadline is not None and monotonic() >= deadline:
        raise SourceError(f"{root} could not be read in the time allowed")


def _content(root: Path, relative: PurePosixPath, path: Path) -> tuple[bytes, bytes]:
    mode = path.lstat().st_mode
    if stat.S_ISLNK(mode):
        target = os.readlink(path)
        # The copy would lose the target, and an edit there would go unnoticed.
        if os.path.isabs(target) or not Path(os.path.realpath(path)).is_relative_to(
            os.path.realpath(root)
        ):
            raise SourceError(f"{root}: the link {str(relative)!r} must stay inside the folder")
        return b"link", os.fsencode(target)
    if not stat.S_ISREG(mode):
        raise SourceError(f"{root}: {str(relative)!r} is not a file, folder or link")
    return b"program" if mode & stat.S_IXUSR else b"file", path.read_bytes()


def _copy_folder(root: Path, identity: str, destination: Path, deadline: float) -> None:
    """Copy a local folder without generated files, provided it still has that identity.

    Stops with SourceError at `deadline`.
    """
    if destination.resolve().is_relative_to(root.resolve()):
        raise SourceError(f"{root} cannot be copied to {destination}, which is inside it")
    changed = f"{root} changed since it was selected"
    if _folder_identity(root, deadline) != identity:
        raise SourceError(changed)

    def generated(folder: str, names: list[str]) -> list[str]:
        _check_deadline(root, deadline)  # once for each folder copied
        inside = Path(folder)
        return [
            name
            for name in names
            if _is_generated(PurePosixPath((inside / name).relative_to(root)))
            and ((inside / name).is_dir() or (inside / name).is_symlink())
        ]

    try:
        shutil.copytree(root, destination, symlinks=True, ignore=generated, dirs_exist_ok=True)
    except OSError as error:
        raise SourceError(f"{root} cannot be copied: {error}") from error
    if _folder_identity(destination, deadline) != identity:
        raise SourceError(changed)

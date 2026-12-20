"""Where managed plugins come from: addresses, versions, fetching and folder hashes."""

from __future__ import annotations

import os
import threading
import time
from collections.abc import Generator
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import override

import pytest

from solarr.managed_plugins import sources
from solarr.managed_plugins.sources import (
    Source,
    SourceError,
    child_environment,
    fetch,
    parse_source,
    select,
)
from tests.managed_plugin_sources import git_address, git_repository, run_git, write_plugin

ADDRESS = "https://plugins.test/example"


@pytest.fixture
def project(tmp_path: Path) -> Path:
    return write_plugin(tmp_path / "sources", name="example", plugin_id="test.example")


@contextmanager
def http_server(handler: type[BaseHTTPRequestHandler]) -> Generator[str]:
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}/example"
    finally:
        server.shutdown()
        thread.join()
        server.server_close()


def served_by(url: str) -> dict[str, str]:
    return {**os.environ, "no_proxy": "127.0.0.1", **git_address(ADDRESS, url)}


# Parsing


@pytest.mark.parametrize(
    "text",
    [
        "",
        "http://example.test/p",
        "git@example.test:p",
        "ssh://example.test/p",
        "https://user:pw@example.test/p",
        "https://token@example.test/p",
        "https://example.test/p?access_token=x",
        "https:///p",
        "https://example.test",
        "https://example.test:port/p",
        "https://example.test/@v1",
        "https://example.test/p q",
        "https://example.test/p\n",
        "https://example.test/p@",
        "https://example.test/p@-x",
        "https://example.test/p@a..b",
        "https://example.test/p@main:evil",
        "relative/path",
        "file:///p",
        "--upload-pack=x",
        "/folder\0name",
    ],
)
def test_refused_sources(text: str) -> None:
    with pytest.raises(SourceError):
        parse_source(text)


@pytest.mark.parametrize(
    "fragment",
    [
        "",
        "egg=x",
        "subdirectory=",
        "subdirectory=.",
        "subdirectory=..",
        "subdirectory=a/../../b",
        "subdirectory=/etc",
        "subdirectory=a\\b",
    ],
)
def test_refused_fragments(fragment: str) -> None:
    with pytest.raises(SourceError):
        parse_source(f"https://h.test/o/r#{fragment}")


@pytest.mark.parametrize(
    "text", ["https://user:hunter2@h.test/p", "https://user:hunter2/x@h.test/p"]
)
def test_refusal_does_not_repeat_credentials(text: str) -> None:
    with pytest.raises(SourceError) as refusal:
        parse_source(text)
    assert "hunter2" not in str(refusal.value)


def test_ref_and_subdirectory() -> None:
    assert parse_source("https://h.test/o/r@v1.2.0#subdirectory=a/b") == Source(
        "https://h.test/o/r", "v1.2.0", "a/b"
    )


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("https://h.test/o/r", Source("https://h.test/o/r", None, None)),
        ("https://h.test/o/r/", Source("https://h.test/o/r", None, None)),
        ("https://h.test:8443/r@feature/x", Source("https://h.test:8443/r", "feature/x", None)),
        ("https://h.test/r@odd@ref", Source("https://h.test/r", "odd@ref", None)),
        ("https://h.test/r#subdirectory=a/", Source("https://h.test/r", None, "a")),
        ("/data/dev/my plugin@2/", Source("/data/dev/my plugin@2", None, None)),
    ],
)
def test_accepted_sources(text: str, expected: Source) -> None:
    assert parse_source(text) == expected


@pytest.mark.parametrize(
    ("text", "address"),
    [
        ("https://h.test/o/r@v1#subdirectory=a/b", "https://h.test/o/r#subdirectory=a/b"),
        ("https://h.test/o/r@odd@ref", "https://h.test/o/r"),
        ("/data/dev/plugin@2", "/data/dev/plugin@2"),
    ],
)
def test_address_leaves_out_the_ref_and_parses_back(text: str, address: str) -> None:
    source = parse_source(text)
    assert source.address == address
    assert parse_source(address) == Source(source.location, None, source.subdirectory)


def test_local_and_git_sources_are_told_apart() -> None:
    assert parse_source("/data/plugin").is_local
    assert not parse_source("https://h.test/r").is_local


# Selecting


def test_newest_release_tag_wins(project: Path) -> None:
    environment = os.environ | git_repository(project, ["v1.2.0", "1.10.0", "v2.0.0rc1", "nightly"])
    selected = select(parse_source(ADDRESS), environment)
    assert selected.tag == "1.10.0"
    assert selected.identity == run_git(project, "rev-parse", "1.10.0")


def test_without_a_release_the_default_branch_is_followed(project: Path) -> None:
    environment = os.environ | git_repository(project, ["v2.0.0rc1", "nightly"])
    selected = select(parse_source(ADDRESS), environment)
    assert selected.tag is None
    assert selected.identity == run_git(project, "rev-parse", "main")


def test_ref_selects_a_tag_branch_or_commit(project: Path) -> None:
    environment = os.environ | git_repository(project, ["v1.0.0", "v2.0.0"])
    run_git(project, "branch", "feature/x", "v1.0.0")
    first = run_git(project, "rev-parse", "v1.0.0")

    by_tag = select(parse_source(f"{ADDRESS}@v1.0.0"), environment)
    by_branch = select(parse_source(f"{ADDRESS}@feature/x"), environment)
    by_commit = select(parse_source(f"{ADDRESS}@{first}"), environment)

    assert (by_tag.identity, by_tag.tag) == (first, "v1.0.0")
    assert (by_branch.identity, by_branch.tag) == (first, None)
    assert (by_commit.identity, by_commit.tag) == (first, None)


def test_annotated_tag_selects_its_commit(project: Path) -> None:
    environment = os.environ | git_repository(project, [])
    run_git(project, "tag", "--annotate", "--message=Release", "v1.0.0")
    selected = select(parse_source(ADDRESS), environment)
    assert selected.identity == run_git(project, "rev-parse", "v1.0.0^{commit}")


def test_unknown_ref_is_named(project: Path) -> None:
    environment = os.environ | git_repository(project, [])
    with pytest.raises(SourceError, match="no-such-ref"):
        select(parse_source(f"{ADDRESS}@no-such-ref"), environment)


def test_empty_repository_is_refused(project: Path) -> None:
    run_git(project, "init", "--quiet")
    environment = os.environ | git_address(ADDRESS, project.as_uri())
    with pytest.raises(SourceError, match="no commits"):
        select(parse_source(ADDRESS), environment)


def test_missing_repository_is_refused(tmp_path: Path) -> None:
    environment = os.environ | git_address(ADDRESS, (tmp_path / "absent").as_uri())
    with pytest.raises(SourceError, match="plugins.test"):
        select(parse_source(ADDRESS), environment)


def test_missing_git_is_named(tmp_path: Path) -> None:
    with pytest.raises(SourceError, match="git is not installed"):
        select(parse_source(ADDRESS), {"PATH": str(tmp_path)})


def test_repository_asking_for_a_password_fails_promptly(tmp_path: Path) -> None:
    class AsksForPassword(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            self.send_response(401)
            self.send_header("WWW-Authenticate", 'Basic realm="private"')
            self.send_header("Content-Length", "0")
            self.end_headers()

        @override
        def log_message(self, format: str, *args: object) -> None:
            pass

    # A desktop session's graphical prompt would wait for a person.
    prompt = tmp_path / "askpass"
    prompt.write_text("#!/bin/sh\nsleep 20\n")
    prompt.chmod(0o755)
    with http_server(AsksForPassword) as url:
        environment = {**served_by(url), "GIT_ASKPASS": str(prompt), "SSH_ASKPASS": str(prompt)}
        started = time.monotonic()
        with pytest.raises(SourceError):
            select(parse_source(ADDRESS), environment)
        assert time.monotonic() - started < 5


def test_repository_that_never_answers_is_given_up_on(monkeypatch: pytest.MonkeyPatch) -> None:
    hung_up = threading.Event()

    class NeverAnswers(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            self.close_connection = True
            self.connection.settimeout(5)
            if self.connection.recv(1) == b"":
                hung_up.set()

        @override
        def log_message(self, format: str, *args: object) -> None:
            pass

    monkeypatch.setattr(sources, "_LIST_SECONDS", 0.5)
    with http_server(NeverAnswers) as url:
        with pytest.raises(SourceError, match="did not answer"):
            select(parse_source(ADDRESS), served_by(url))
        # Git's own helper process holds the connection; it must not outlive the command.
        assert hung_up.wait(3)


# Fetching


def test_fetch_checks_out_the_commit_with_history_and_tags(project: Path, tmp_path: Path) -> None:
    environment = os.environ | git_repository(project, ["v1.0.0"])
    (project / "src" / "example.py").write_text("later = True\n")
    git_repository(project, ["v2.0.0"])
    source = parse_source(f"{ADDRESS}@v1.0.0")
    identity = select(source, environment).identity

    fetched = fetch(source, identity, tmp_path / "fetched", environment)

    assert run_git(fetched, "rev-parse", "HEAD") == identity
    assert run_git(fetched, "describe", "--tags", "v2.0.0") == "v2.0.0"
    assert run_git(fetched, "branch", "--show-current") == ""
    assert "later" not in (fetched / "src" / "example.py").read_text()


def test_fetch_ignores_the_repository_of_a_calling_git_hook(project: Path, tmp_path: Path) -> None:
    other = write_plugin(tmp_path / "other", name="other", plugin_id="test.other")
    git_repository(other, [])
    environment = os.environ | git_repository(project, ["v1.0.0"])
    environment |= {"GIT_DIR": str(other / ".git"), "GIT_WORK_TREE": str(other)}
    source = parse_source(ADDRESS)
    identity = select(source, environment).identity

    fetched = fetch(source, identity, tmp_path / "fetched", environment)

    assert run_git(fetched, "rev-parse", "HEAD") == identity
    assert run_git(other, "branch", "--show-current") == "main"


def test_fetch_returns_the_subdirectory(tmp_path: Path) -> None:
    repository = tmp_path / "example"
    write_plugin(repository / "plugins", name="inner", plugin_id="test.inner")
    (repository / "escape").symlink_to(tmp_path)
    environment = os.environ | git_repository(repository, [])
    source = parse_source(f"{ADDRESS}#subdirectory=plugins/inner")
    identity = select(source, environment).identity

    fetched = fetch(source, identity, tmp_path / "fetched", environment)
    assert fetched == tmp_path / "fetched" / "plugins" / "inner"
    assert (fetched / "pyproject.toml").is_file()

    for number, subdirectory in enumerate(["absent", "escape"]):
        refused = parse_source(f"{ADDRESS}#subdirectory={subdirectory}")
        with pytest.raises(SourceError, match=subdirectory):
            fetch(refused, identity, tmp_path / f"refused{number}", environment)


@pytest.mark.parametrize("identity", ["0" * 40, "--orphan=x", "main"])
def test_fetch_refuses_anything_but_a_commit_it_has(
    project: Path, tmp_path: Path, identity: str
) -> None:
    environment = os.environ | git_repository(project, [])
    with pytest.raises(SourceError):
        fetch(parse_source(ADDRESS), identity, tmp_path / "fetched", environment)


# Local folders


def local_identity(project: Path) -> str:
    selected = select(parse_source(str(project)), {})
    assert selected.tag is None
    return selected.identity


def test_local_edit_changes_the_identity(project: Path) -> None:
    identities = [local_identity(project)]
    assert identities[0].startswith("sha256:")
    module = project / "src" / "example.py"
    module.write_text(module.read_text() + "# edited\n")
    identities.append(local_identity(project))
    module.rename(module.with_name("renamed.py"))
    identities.append(local_identity(project))
    (project / "src" / "build").mkdir()
    (project / "src" / "build" / "__init__.py").touch()
    identities.append(local_identity(project))
    (project / "alias.py").symlink_to("src/renamed.py")
    identities.append(local_identity(project))
    assert len(set(identities)) == len(identities)


@pytest.mark.parametrize(
    "folder", [".git", "__pycache__", "src/__pycache__", ".venv", "dist", "build"]
)
def test_generated_folders_do_not_change_the_identity(project: Path, folder: str) -> None:
    before = local_identity(project)
    (project / folder).mkdir()
    (project / folder / "content").write_text("generated")
    (project / folder / "outside").symlink_to("/usr/bin/python3")
    assert local_identity(project) == before


def test_fetch_copies_a_local_folder(project: Path, tmp_path: Path) -> None:
    for folder in (".git", ".venv", "dist", "src/__pycache__"):
        (project / folder).mkdir()
        (project / folder / "content").write_text("generated")
    source = parse_source(str(project))

    fetched = fetch(source, local_identity(project), tmp_path / "fetched", {})

    assert fetched == tmp_path / "fetched"
    assert local_identity(fetched) == local_identity(project)
    # Builds that take their version from tags need the repository.
    assert (fetched / ".git" / "content").is_file()
    assert not any((fetched / name).exists() for name in (".venv", "dist", "src/__pycache__"))


def test_a_linked_virtual_environment_is_left_out(project: Path, tmp_path: Path) -> None:
    # uv and IDEs often make .venv a link to an environment elsewhere.
    elsewhere = tmp_path / "environments" / "example"
    elsewhere.mkdir(parents=True)
    before = local_identity(project)
    (project / ".venv").symlink_to(elsewhere)
    assert local_identity(project) == before

    fetched = fetch(parse_source(str(project)), before, tmp_path / "fetched", {})

    assert not (fetched / ".venv").exists()
    assert not (fetched / ".venv").is_symlink()


def test_fetch_refuses_a_local_folder_that_changed(project: Path, tmp_path: Path) -> None:
    identity = local_identity(project)
    (project / "src" / "example.py").write_text("changed = True\n")
    with pytest.raises(SourceError, match="changed"):
        fetch(parse_source(str(project)), identity, tmp_path / "fetched", {})


def test_fetch_never_copies_a_folder_into_itself(project: Path) -> None:
    with pytest.raises(SourceError, match="inside"):
        fetch(parse_source(str(project)), local_identity(project), project / "staging", {})
    assert not (project / "staging").exists()


def test_missing_local_folder_is_refused(tmp_path: Path) -> None:
    with pytest.raises(SourceError, match="absent"):
        select(parse_source(str(tmp_path / "absent")), {})


def test_unreadable_local_folder_is_refused(project: Path) -> None:
    if os.geteuid() == 0:
        pytest.skip("root reads every folder")
    project.parent.chmod(0)
    try:
        with pytest.raises(SourceError, match="cannot be read"):
            select(parse_source(str(project)), {})
    finally:
        project.parent.chmod(0o755)


@pytest.mark.parametrize("target", ["../outside", "/usr/bin/python3"])
def test_link_leaving_a_local_folder_is_refused(project: Path, target: str) -> None:
    (project / "link").symlink_to(target)
    with pytest.raises(SourceError, match="link"):
        local_identity(project)


def test_pipe_in_a_local_folder_is_refused(project: Path) -> None:
    os.mkfifo(project / "pipe")
    with pytest.raises(SourceError, match="pipe"):
        local_identity(project)


# Environment


def test_child_environment() -> None:
    given = {
        "SOLARR_API_KEY": "secret",
        "PATH": "/bin",
        "GIT_TERMINAL_PROMPT": "1",
        "GIT_DIR": "/elsewhere/.git",
        "GIT_WORK_TREE": "/elsewhere",
        "GIT_INDEX_FILE": "/elsewhere/.git/index",
    }
    assert child_environment(given) == {
        "PATH": "/bin",
        "GIT_ASKPASS": "",
        "GIT_TERMINAL_PROMPT": "0",
        "UV_PYTHON_DOWNLOADS": "never",
    }
    assert given["SOLARR_API_KEY"] == "secret"

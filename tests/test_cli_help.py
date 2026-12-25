"""What ``solarr`` says before it does anything: its own help, and a mistyped command."""

from __future__ import annotations

import argparse
import re
from pathlib import Path

import pytest

from solarr import cli
from solarr_cli import run
from solarr_cli.hosting import Host
from solarr_cli.parser import build_parser

_CLI_GUIDE = Path(__file__).parent.parent / "docs" / "cli.md"


@pytest.fixture(autouse=True)
def _plain_wide_terminal(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep the caller's width and colours out of the text these tests read."""

    monkeypatch.setenv("COLUMNS", "80")
    monkeypatch.setenv("NO_COLOR", "1")
    monkeypatch.delenv("FORCE_COLOR", raising=False)


def _refusal(capsys: pytest.CaptureFixture[str], *words: str) -> str:
    with pytest.raises(SystemExit) as finished:
        cli.main(list(words))
    assert finished.value.code == 2
    printed = capsys.readouterr()
    assert printed.out == ""
    return printed.err


def _areas(host: Host | None) -> dict[str, list[str]]:
    """The commands under each heading of the top-level help."""

    areas: dict[str, list[str]] = {}
    heading = ""
    for line in build_parser(host).format_help().splitlines():
        if re.fullmatch(r"\S.*:", line):
            heading = line.removesuffix(":")
        elif (row := re.match(r"  ([a-z][a-z-]*)(\s|$)", line)) and heading != "options":
            areas.setdefault(heading, []).append(row[1])
    return areas


def _commands(host: Host | None) -> set[str]:
    (action,) = (
        action
        for action in build_parser(host)._actions
        if isinstance(action, argparse._SubParsersAction)
    )
    return set(action.choices)


def test_the_help_opens_with_what_the_command_does(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as finished:
        cli.main(["--help"])

    assert finished.value.code == 0
    usage, description, *_ = capsys.readouterr().out.split("\n\n")
    assert "COMMAND" in usage
    assert "diagnostics" not in usage
    assert description.startswith("Manage a library of series and movies")


@pytest.mark.parametrize("host", (cli.HOST, None), ids=("application", "client alone"))
def test_the_help_lists_every_command_once_under_an_area(host: Host | None) -> None:
    areas = _areas(host)
    listed = [name for names in areas.values() for name in names]

    assert sorted(listed) == sorted(_commands(host))
    # Where a command nobody gave an area lands.
    assert "Other" not in areas


@pytest.mark.reads_docs
def test_the_help_groups_commands_as_the_guide_does() -> None:
    commands = _commands(cli.HOST)
    documented: dict[str, list[str]] = {}
    for area, cell in re.findall(r"^\| (\w+) \| (.*?) \|", _CLI_GUIDE.read_text(), re.MULTILINE):
        for name in re.findall(r"`([a-z-]+)", re.sub(r"\([^)]*\)", "", cell)):
            if name in commands and name not in documented.setdefault(area, []):
                documented[area].append(name)

    assert list(_areas(cli.HOST).items()) == list(documented.items())


@pytest.mark.parametrize(
    ("words", "said"),
    (
        (("releases",), "solarr: error: unknown command 'releases'. Did you mean 'release'?"),
        (("Serach",), "solarr: error: unknown command 'Serach'. Did you mean 'search'?"),
        (("movie", "lst"), "solarr movie: error: unknown command 'lst'. Did you mean 'list'?"),
        (("xyzzy",), "solarr: error: unknown command 'xyzzy'."),
    ),
    ids=("command", "capital", "action", "nothing close"),
)
def test_a_mistyped_command_gets_a_short_answer(
    words: tuple[str, ...],
    said: str,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("sys.argv", ["solarr"])
    program = said.split(":")[0]

    assert _refusal(capsys, *words) == f"{said}\nRun '{program} --help' for the commands.\n"


def test_a_client_alone_never_suggests_a_command_it_lacks(
    capsys: pytest.CaptureFixture[str],
) -> None:
    with pytest.raises(SystemExit):
        run(["serve"], None)

    assert "'serve'?" not in capsys.readouterr().err

"""How ``solarr`` prints a result: JSON for a program, a text layout for a person."""

from __future__ import annotations

import argparse
import io
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

import solarr
from solarr import cli
from solarr_cli.commands import COMMANDS, HttpCommand
from solarr_cli.hosting import Local
from solarr_cli.output import Column, Columns, as_text, instant, print_text, size
from solarr_cli.parser import build_parser

_PARSE = ("parse", "Show.S01E02.1080p.WEB-DL-GRP")
_DOCUMENT = json.loads(Path(solarr.__file__).with_name("openapi.json").read_text())


def _on_a_terminal(*arguments: str) -> tuple[int, str]:
    """What the command prints when its standard output is a terminal."""

    ours, theirs = os.openpty()
    process = subprocess.Popen(
        (sys.executable, "-m", "solarr.cli", *arguments),
        stdin=subprocess.DEVNULL,
        stdout=theirs,
        stderr=subprocess.PIPE,
    )
    os.close(theirs)
    shown = b""
    try:
        while chunk := os.read(ours, 65536):
            shown += chunk
    except OSError:
        pass  # Linux says a terminal nobody holds any more is an error, not an end.
    finally:
        os.close(ours)
    process.communicate(timeout=60)
    return process.returncode, shown.decode().replace("\r\n", "\n")


def test_a_terminal_gets_text_and_the_option_overrides_it() -> None:
    status, shown = _on_a_terminal(*_PARSE)
    assert status == 0
    assert shown.startswith("input: Show.S01E02.1080p.WEB-DL-GRP\ninterpretations:\n")
    assert "\n    resolution: 1080\n" in shown

    status, shown = _on_a_terminal(*_PARSE, "--output", "json")
    assert status == 0
    assert json.loads(shown)["interpretations"][0]["quality"]["resolution"] == 1080


def test_a_pipe_gets_json_and_the_option_overrides_it(capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main([*_PARSE]) == 0
    piped = capsys.readouterr().out
    assert piped == json.dumps(json.loads(piped), sort_keys=True) + "\n"

    # Before the command's words or after them, by either name.
    shown: set[str] = set()
    for invocation in (["-o", "text", *_PARSE], [*_PARSE, "--output=text"]):
        assert cli.main(invocation) == 0
        shown.add(capsys.readouterr().out)
    [text] = shown
    assert text.startswith("input: Show.S01E02")

    assert cli.main(["-o", "text", *_PARSE, "-o", "json"]) == 0
    assert capsys.readouterr().out == piped

    with pytest.raises(SystemExit) as finished:
        cli.main(["-o", "yaml", *_PARSE])
    assert finished.value.code == 2


def test_every_command_takes_the_option() -> None:
    def leaves(parser: argparse.ArgumentParser) -> list[argparse.ArgumentParser]:
        groups = [item for item in parser._actions if isinstance(item, argparse._SubParsersAction)]
        return [
            parser,
            *(leaf for group in groups for c in group.choices.values() for leaf in leaves(c)),
        ]

    parsers = leaves(build_parser(cli.HOST))
    assert len(parsers) > 100
    assert [p.prog for p in parsers if "--output" not in p._option_string_actions] == []


def test_a_failure_is_said_the_same_way_in_both_formats(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    outcome = Local([{"name": "one", "status": "failed"}], failure="1 of 1 plugins failed")
    monkeypatch.setattr(cli, "_execute_local", lambda arguments: outcome)
    printed: dict[str, str] = {}
    for chosen in ("json", "text"):
        assert cli.main([*_PARSE, "-o", chosen]) == 1
        captured = capsys.readouterr()
        assert captured.err == "error: 1 of 1 plugins failed\n"
        printed[chosen] = captured.out
    assert json.loads(printed["json"]) == [{"name": "one", "status": "failed"}]
    assert printed["text"] == "NAME  STATUS\none   failed\n"


def test_a_list_is_a_table_of_what_fits_a_cell() -> None:
    rows = [
        {"key": "hd", "on": True, "tags": [1, 2], "note": None, "configuration": {"a": 1}},
        {"key": "ultra", "on": False, "tags": [], "note": None, "configuration": {}},
    ]
    assert as_text(rows) == "KEY    ON   TAGS\nhd     yes  1, 2\nultra  no   -"
    assert as_text([]) == as_text({}) == "Nothing to show."
    assert as_text(["a", 2]) == "a\n2"
    # With nothing that fits a cell, the rows are shown whole rather than not at all.
    assert as_text([{"a": {"b": 1}}, {"a": {"b": 2}}]) == "a:\n  b: 1\n\na:\n  b: 2"


def test_a_page_is_its_rows_and_says_when_there_are_more() -> None:
    page = {"items": [{"id": 1}], "page": 1, "pages": 1, "total": 1, "page_size": 50}
    assert as_text(page) == "ID\n1"
    assert as_text({**page, "pages": 3, "total": 120}).endswith("\n1\n\nPage 1 of 3, 120 in total.")
    beyond = as_text({**page, "items": [], "page": 4, "pages": 3, "total": 120})
    assert beyond == "Nothing to show.\n\nPage 4 of 3, 120 in total."
    # A title's own items are a field of it, not a page.
    assert as_text({"title": "T", "items": [{"key": "a"}]}) == "title: T\nitems:\n  KEY\n  a"


def test_an_item_is_shown_whole() -> None:
    item = {"title": "T", "files": [{"path": "a", "quality": {"name": "hd"}}], "gone": []}
    assert as_text(item) == "title: T\nfiles:\n  path: a\n  quality:\n    name: hd\ngone: -"
    assert as_text(True) == "yes"


def test_chosen_columns_reach_into_a_row_and_say_what_is_missing() -> None:
    chosen = Columns((Column("RELEASE", "release.title"), Column("SIZE", "size", size)), "checks")
    rows = [{"release": {"title": "A.B"}, "size": 1536}, {"release": None}]
    assert as_text({"checks": rows}, chosen) == "RELEASE  SIZE\nA.B      1.5 KiB\n-        -"


def test_values_are_written_for_a_reader() -> None:
    assert [size(value) for value in (0, 1023, 5 * 1024**3, 3 * 1024**5)] == [
        "0 B",
        "1023 B",
        "5.0 GiB",
        "3072.0 TiB",
    ]
    assert instant("2026-12-24T10:20:30.123456+00:00") == "2026-12-24 10:20:30+00:00"
    assert instant("later") == "later"


def test_a_name_from_outside_cannot_drive_the_terminal() -> None:
    hostile = "A\x1b[2J\x07B\nC\u202eD"
    assert as_text([{"title": hostile}]) == "TITLE\nA\\x1b[2J\\x07B C\\u202eD"
    assert as_text({hostile: hostile}).isprintable()


def test_wide_characters_keep_the_columns_straight() -> None:
    lines = as_text([{"a": "映画", "b": "x"}, {"a": "film", "b": "y"}]).splitlines()
    assert lines == ["A     B", "映画  x", "film  y"]


def test_a_terminal_that_cannot_show_a_title_still_gets_an_answer(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    raw = io.BytesIO()
    monkeypatch.setattr(sys, "stdout", io.TextIOWrapper(raw, encoding="ascii"))
    print_text("Amélie")
    assert raw.getvalue() == b"Am\\xe9lie\n"


def _schema(reference: dict[str, Any]) -> dict[str, Any]:
    """The object a schema names, through a reference, a list or an optional."""

    if "$ref" in reference:
        return _schema(_DOCUMENT["components"]["schemas"][reference["$ref"].rsplit("/", 1)[1]])
    if "items" in reference and reference.get("type") == "array":
        return _schema(reference["items"])
    for option in reference.get("anyOf", ()):
        if option.get("type") != "null":
            return _schema(option)
    return reference


@pytest.mark.parametrize(
    "command",
    [command for command in COMMANDS if command.columns is not None],
    ids=lambda command: " ".join(command.words),
)
def test_a_chosen_column_is_a_field_the_route_answers_with(command: HttpCommand) -> None:
    assert command.columns is not None
    answered = _DOCUMENT["paths"][command.route][command.method.lower()]["responses"]["200"]
    schema = answered["content"]["application/json"]["schema"]
    row = _schema(schema)
    if "array" not in str(schema.get("type")):
        row = _schema(row["properties"][command.columns.rows])
    for column in command.columns.columns:
        found = row
        for name in column.field.split("."):
            found = _schema(found["properties"][name])
        assert found.get("type") not in ("object", "array"), column.field


def test_the_commands_people_read_most_have_chosen_columns() -> None:
    chosen = {" ".join(command.words) for command in COMMANDS if command.columns is not None}
    assert chosen == {
        "queue",
        "library list",
        "release search",
        "history",
        "wanted",
        "blocklist list",
        "health",
        "logs",
    }
    assert all(
        re.fullmatch(r"[A-Z]+", c.header) for k in COMMANDS if k.columns for c in k.columns.columns
    )

"""``solarr-cli`` is a client of its own: nothing it needs comes from the application."""

from __future__ import annotations

import json
import os
import subprocess
import sys

import pytest

import solarr_cli

from .conftest import QuietHandler, serve

#: The client as a machine without the application runs it: importing it would fail.
_WITHOUT_THE_APPLICATION = """
import sys
sys.modules["solarr"] = None
sys.modules["solarr_parser"] = None
sys.modules["solarr_plugin_api"] = None
from solarr_cli import run
raise SystemExit(run(sys.argv[1:], None))
"""


def _client(*arguments: str, url: str = "") -> subprocess.CompletedProcess[str]:
    environment = {
        name: value for name, value in os.environ.items() if not name.startswith("SOLARR_")
    }
    environment["SOLARR_API_KEY"] = "key"
    if url:
        environment["SOLARR_URL"] = url
    return subprocess.run(
        (sys.executable, "-c", _WITHOUT_THE_APPLICATION, *arguments),
        check=False,
        capture_output=True,
        text=True,
        env=environment,
        timeout=60,
    )


class _Answers(QuietHandler):
    def do_GET(self) -> None:
        payload = json.dumps([{"seen": self.path}]).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)


def test_the_client_makes_a_request_without_the_application() -> None:
    with serve(_Answers) as url:
        answered = _client("series", "list", url=url)

    assert answered.returncode == 0, answered.stderr
    assert json.loads(answered.stdout) == [{"seen": "/api/v1/series"}]


@pytest.mark.parametrize(
    "arguments",
    (("serve",), ("import", "sonarr", "x"), ("catalog", "repair-duplicates"), ("parse", "x")),
    ids=lambda arguments: arguments[0],
)
def test_a_client_alone_does_not_offer_the_hosts_commands(arguments: tuple[str, ...]) -> None:
    refused = _client(*arguments)

    assert refused.returncode == 2
    assert f"unknown command {arguments[0]!r}" in refused.stderr


def test_a_client_alone_has_no_database_and_says_what_it_needs() -> None:
    assert "unrecognized arguments" in _client("series", "list", "--database", "x").stderr
    assert "--server or SOLARR_URL is required" in _client("series", "list").stderr


def test_an_installed_application_adds_its_commands_to_the_same_command() -> None:
    with pytest.raises(SystemExit) as finished:
        solarr_cli.main(["serve", "--help"])

    assert finished.value.code == 0

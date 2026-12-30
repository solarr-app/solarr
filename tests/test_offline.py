"""Tests, and the processes they start, reach no other machine."""

from __future__ import annotations

import socket
import subprocess
import sys

import pytest

#: A documentation address (RFC 5737), which nothing answers.
ELSEWHERE = "192.0.2.1"


def test_a_test_cannot_look_up_or_reach_another_machine() -> None:
    with pytest.raises(OSError, match="tests are offline"):
        socket.getaddrinfo("example.invalid", 443)
    with pytest.raises(OSError, match="tests are offline"):
        socket.gethostbyname("example.invalid")
    with (
        socket.socket(type=socket.SOCK_DGRAM) as datagrams,
        pytest.raises(OSError, match="tests are offline"),
    ):
        datagrams.sendto(b"", (ELSEWHERE, 9))
    with (
        socket.socket() as connection,
        pytest.raises(OSError, match="tests are offline"),
    ):
        connection.connect((ELSEWHERE, 443))


def test_a_process_a_test_starts_is_offline_too() -> None:
    program = "import socket; socket.getaddrinfo('example.invalid', 443)"
    result = subprocess.run(
        (sys.executable, "-c", program), check=False, capture_output=True, text=True
    )
    assert "tests are offline" in result.stderr


def test_this_machine_stays_reachable() -> None:
    with socket.create_server(("127.0.0.1", 0)) as listener:
        port = listener.getsockname()[1]
        for host in ("127.0.0.1", "localhost"):
            socket.create_connection((host, port), timeout=5).close()

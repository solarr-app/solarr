"""Refuse every connection a test opens to another machine.

``tests/conftest.py`` imports this for the tests themselves and puts its folder on
``PYTHONPATH``, so each Python process a test starts loads it too. A real host
otherwise asks TMDB, TheTVDB and TVmaze about the sources a new library gets.
"""

from __future__ import annotations

import sys
from ipaddress import ip_address

_LOOKUPS = {"socket.getaddrinfo", "socket.gethostbyname"}
_SENDS = {"socket.connect", "socket.sendto", "socket.sendmsg"}


def _is_elsewhere(host: object, *, lookup: bool) -> bool:
    name = host.decode() if isinstance(host, bytes) else host
    if not isinstance(name, str) or name in {"", "localhost"}:
        return False
    try:
        address = ip_address(name.partition("%")[0])
    except ValueError:
        return True
    # Reading a numeric address asks no one; connecting to it does.
    return not lookup and not (address.is_loopback or address.is_unspecified)


def _refuse_other_machines(event: str, arguments: tuple[object, ...]) -> None:
    if event in _LOOKUPS:
        host, lookup = arguments[0], True
    elif event in _SENDS and isinstance(arguments[1], tuple):
        host, lookup = arguments[1][0], False
    else:
        return
    if _is_elsewhere(host, lookup=lookup):
        raise OSError(f"tests are offline: refused {host!r}")


# An audit hook stays for the life of the process, so it is installed once, here.
sys.addaudithook(_refuse_other_machines)

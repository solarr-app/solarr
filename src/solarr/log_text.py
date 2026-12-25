"""Text shaping for host log lines that quote a provider's own words."""

from __future__ import annotations

import logging
import re
from typing import override

__all__ = [
    "REMOVED",
    "CredentialFilter",
    "counted",
    "may_be_secret",
    "redact_credentials",
    "strip_urls",
]

# A client's or plugin's message can echo a release link. Its signed token or
# tracker pass is no configured secret the log redactor knows, so a log line
# quoting such a message drops URLs whole (ADR-0049).
# A magnet link has no ``//`` and can carry a tracker passkey.
_URL = re.compile(r"\b(?:[a-z][a-z0-9+.\-]*://|magnet:)\S+", re.IGNORECASE)


REMOVED = "(removed)"

# Credential-bearing names, after upstream's ``CleanseLogMessage``. The long
# names are matched anywhere a ``name=value`` pair appears; the short, generic
# ones only as a query or form parameter, where they are unambiguous.
_CREDENTIAL_NAME = r"[a-z0-9_\-]*(?:api[_\-]?key|token|passkey|passwo?rd|passwd|secret|authkey)"
_REDACTIONS: tuple[tuple[re.Pattern[str], str], ...] = (
    # URL userinfo: scheme://user:password@host
    # Greedy to the last "@" before the path, so an unencoded "@" in a
    # password cannot leave its tail behind.
    (re.compile(r"(?<=://)[^\s/?#]+@"), f"{REMOVED}@"),
    # JSON or Python-literal pairs: "api_key": "value"
    (
        re.compile(
            rf"""(?i)(["']{_CREDENTIAL_NAME}["']\s*:\s*["'])[^"']*(["'])""",
        ),
        rf"\g<1>{REMOVED}\g<2>",
    ),
    # name=value anywhere, for credential-named keys
    (re.compile(rf"(?i)\b({_CREDENTIAL_NAME})=[^&\s;\"',#]+"), rf"\g<1>={REMOVED}"),
    # unquoted-name pairs: api_key: value, token: "value"
    (
        re.compile(rf"""(?i)(\b{_CREDENTIAL_NAME}\s*:\s*["']?)[^\s,;"']+"""),
        rf"\g<1>{REMOVED}",
    ),
    # short generic names only as query or form parameters
    (
        re.compile(r"(?i)(?<=[?&;])(auth|user|username|uid|api|account|key|u|tp|r)=[^&\s;\"',#]+"),
        rf"\g<1>={REMOVED}",
    ),
    # header values
    (
        re.compile(r"(?i)\b(authorization\s*[:=]\s*(?:(?:bearer|basic|token)\s+)?)[^\s,;\"']+"),
        rf"\g<1>{REMOVED}",
    ),
    (re.compile(r"(?i)\b(x-api-key\s*[:=]\s*)[^\s,;\"']+"), rf"\g<1>{REMOVED}"),
    # tracker announce passkeys, in either position
    (
        re.compile(r"(?i)(announce(?:\.php)?(?:/|%2f|\?passkey=|%3fpasskey%3d))[a-z0-9]{16,}"),
        rf"\g<1>{REMOVED}",
    ),
    (re.compile(r"(?i)(?<=/)[a-z0-9]{16,}(?=(?:/|%2f)announce)"), REMOVED),
)


def redact_credentials(text: str) -> str:
    """``text`` with every credential-shaped value removed, whoever's it is.

    The patterns need no stored configuration, so text that leaves the host
    as a refusal or a stored message gets them as well as the log.
    """

    for pattern, replacement in _REDACTIONS:
        text = pattern.sub(replacement, text)
    return text


def strip_urls(text: str) -> str:
    return _URL.sub("(url)", text)


class CredentialFilter(logging.Filter):
    """Redact credentials from records a library formats itself.

    The ASGI server's access log writes each request line whole, and the
    ecosystem's clients authenticate in the query string (``?apikey=`` is
    upstream's documented form, and Seerr sends it on every poll), so without
    this every such request wrote the host's own API key to its log.
    """

    @override
    def filter(self, record: logging.LogRecord) -> bool:
        # Each argument is redacted where it stands rather than the message
        # being formatted early: uvicorn's access formatter unpacks the
        # request line's parts from ``args`` itself.
        if isinstance(record.msg, str):
            record.msg = redact_credentials(record.msg)
        if isinstance(record.args, tuple):
            record.args = tuple(
                redact_credentials(value) if isinstance(value, str) else value
                for value in record.args
            )
        return True


def counted(count: int, one: str, many: str | None = None) -> str:
    """``1 file``, ``3 files``: a count in a sentence a person reads."""

    return f"{count} {one if count == 1 else many or one + 's'}"


_NOT_SECRET_WORDS = frozenset({"true", "false", "yes", "no", "on", "off", "none", "null"})
_SHORT_NUMBER = re.compile(r"[+-]?\d{1,10}(?:\.\d+)?")


def may_be_secret(value: str) -> bool:
    """Whether an unclassifiable stored value could be a credential.

    Substituting every stored value turns ``1``, ``true`` or ``torrent`` into
    the removal marker wherever they appear in diagnostics. What is left out
    is only what no credential looks like: a value shorter than eight
    characters, a boolean word, or a short number (a port, a count, an id). A
    long number, any URL and any other string of eight characters or more are
    still treated as secrets, and the credential-shaped patterns apply to all
    text regardless (ADR-0049).
    """

    stripped = value.strip()
    if len(stripped) < 8 or stripped.casefold() in _NOT_SECRET_WORDS:
        return False
    return _SHORT_NUMBER.fullmatch(stripped) is None

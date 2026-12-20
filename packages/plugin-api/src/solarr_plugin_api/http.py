"""Strict HTTP recipient identity shared by configuration and transport checks."""

from ipaddress import IPv6Address
from urllib.parse import urlsplit


def http_origin(url: str) -> tuple[str, str, int]:
    """Return a normalized origin without accepting ambiguous credential recipients."""
    try:
        if any(character.isspace() or ord(character) < 32 for character in url):
            raise ValueError
        parsed = urlsplit(url)
        if (
            parsed.scheme not in {"http", "https"}
            or not parsed.hostname
            or parsed.username is not None
            or parsed.password is not None
            or "\\" in parsed.netloc
            or "%" in parsed.hostname
        ):
            raise ValueError
        hostname = parsed.hostname.encode("idna").decode("ascii").lower()
        if ":" in hostname:
            hostname = IPv6Address(hostname).compressed
        port = parsed.port
        if port == 0 or parsed.netloc.endswith(":"):
            raise ValueError
        return (
            parsed.scheme,
            hostname,
            port if port is not None else (443 if parsed.scheme == "https" else 80),
        )
    except ValueError:
        raise ValueError("invalid HTTP destination") from None

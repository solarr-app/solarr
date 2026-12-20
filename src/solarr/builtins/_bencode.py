"""Minimal bencode reading used by the qBittorrent adapter.

Only what the adapter needs: computing a v1 info-hash from a fetched
``.torrent`` file. The hash is taken over the raw byte span of the ``info``
value, not a re-encoding, so no canonical-ordering assumption is required.
"""

from __future__ import annotations

from hashlib import sha1


class BencodeError(ValueError):
    pass


def info_hash(torrent: bytes) -> str:
    """Return the hex v1 info-hash of one ``.torrent`` payload."""

    if not torrent.startswith(b"d"):
        raise BencodeError("torrent payload is not a bencoded dictionary")
    index = 1
    while index < len(torrent) and torrent[index : index + 1] != b"e":
        key, index = _parse_bytes(torrent, index)
        start = index
        index = _skip_value(torrent, index)
        if key == b"info":
            return sha1(torrent[start:index]).hexdigest()
    raise BencodeError("torrent payload has no info dictionary")


def _parse_bytes(data: bytes, index: int) -> tuple[bytes, int]:
    separator = data.find(b":", index)
    if separator < 0:
        raise BencodeError("malformed bencoded string")
    try:
        length = int(data[index:separator])
    except ValueError as error:
        raise BencodeError("malformed bencoded string length") from error
    if length < 0 or separator + 1 + length > len(data):
        raise BencodeError("bencoded string exceeds payload")
    start = separator + 1
    return data[start : start + length], start + length


def _skip_value(data: bytes, index: int) -> int:
    if index >= len(data):
        raise BencodeError("truncated bencoded value")
    lead = data[index : index + 1]
    if lead == b"i":
        end = data.find(b"e", index)
        if end < 0:
            raise BencodeError("malformed bencoded integer")
        return end + 1
    if lead in (b"l", b"d"):
        index += 1
        while index < len(data) and data[index : index + 1] != b"e":
            if lead == b"d":
                _key, index = _parse_bytes(data, index)
            index = _skip_value(data, index)
        if index >= len(data):
            raise BencodeError("unterminated bencoded container")
        return index + 1
    if lead.isdigit():
        _value, index = _parse_bytes(data, index)
        return index
    raise BencodeError("unknown bencoded value")

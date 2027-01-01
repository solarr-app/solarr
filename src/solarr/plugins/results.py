"""Declared plugin result codecs. Workers send JSON, never executable object graphs."""

from __future__ import annotations

from functools import cache
from typing import Any

from pydantic import TypeAdapter

from solarr_plugin_api import (
    ActivitySnapshot,
    DownloadHandle,
    DownloadStatus,
    MediaServerUser,
    MetadataBridgeResult,
    MetadataCandidate,
    MetadataDiscoveryPage,
    MetadataPerson,
    MetadataResult,
    MetadataTitleExplore,
    MetadataUpdates,
    ProbeResult,
    QuickConnectChallenge,
    QuickConnectState,
    Release,
    ReleaseNfo,
)


@cache
def _codec(kind: str, method: str) -> TypeAdapter[Any]:
    match method:
        case "probe":
            return TypeAdapter(ProbeResult)
        case "lookup":
            return TypeAdapter(MetadataResult | None)
        case "browse":
            return TypeAdapter(MetadataDiscoveryPage)
        case "bridge_identifier":
            return TypeAdapter(MetadataBridgeResult | None)
        case "explore_title":
            return TypeAdapter(MetadataTitleExplore | None)
        case "lookup_person":
            return TypeAdapter(MetadataPerson | None)
        case "updated_since":
            return TypeAdapter(MetadataUpdates)
        case "search" if kind == "metadata provider":
            return TypeAdapter(tuple[MetadataCandidate, ...])
        case "search" | "recent":
            return TypeAdapter(tuple[Release, ...])
        case "read_nfo":
            return TypeAdapter(ReleaseNfo)
        case "add":
            return TypeAdapter(DownloadHandle)
        case "status" | "inspect":
            return TypeAdapter(DownloadStatus)
        case "transfers":
            return TypeAdapter(tuple[DownloadStatus, ...] | None)
        case "snapshot":
            return TypeAdapter(ActivitySnapshot)
        case "searches":
            return TypeAdapter(bool)
        case "update_library":
            return TypeAdapter(tuple[str, ...])
        case "list_users":
            return TypeAdapter(tuple[MediaServerUser, ...])
        case "authenticate_user" | "complete_quick_connect":
            return TypeAdapter(MediaServerUser | None)
        case "quick_connect_enabled":
            return TypeAdapter(bool)
        case "start_quick_connect":
            return TypeAdapter(QuickConnectChallenge)
        case "check_quick_connect":
            return TypeAdapter(QuickConnectState)
        case "minimum_seeders":
            return TypeAdapter(int)
        case "notify" | "remove":
            return TypeAdapter(type(None))
        case _:
            raise ValueError(f"unsupported plugin call: {method}")


def encode_result(kind: str, method: str, value: object) -> str:
    return _codec(kind, method).dump_json(value, warnings="error").decode()


def decode_result(kind: str, method: str, value: str) -> object:
    return _codec(kind, method).validate_json(value, strict=True)

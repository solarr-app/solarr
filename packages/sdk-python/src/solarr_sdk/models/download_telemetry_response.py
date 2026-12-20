from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

T = TypeVar("T", bound="DownloadTelemetryResponse")


@_attrs_define
class DownloadTelemetryResponse:
    """Optional live transfer measurements supplied by a download client.

    Attributes:
        download_speed (int | None):
        eta_seconds (int | None):
        file_names (list[str]):
        name (None | str):
        peers (int | None):
        progress (float | None):
        ratio (float | None):
        remaining_bytes (int | None):
        seeds (int | None):
        total_bytes (int | None):
        tracker_hosts (list[str]):
        upload_speed (int | None):
    """

    download_speed: int | None
    eta_seconds: int | None
    file_names: list[str]
    name: None | str
    peers: int | None
    progress: float | None
    ratio: float | None
    remaining_bytes: int | None
    seeds: int | None
    total_bytes: int | None
    tracker_hosts: list[str]
    upload_speed: int | None
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        download_speed: int | None
        download_speed = self.download_speed

        eta_seconds: int | None
        eta_seconds = self.eta_seconds

        file_names = self.file_names

        name: None | str
        name = self.name

        peers: int | None
        peers = self.peers

        progress: float | None
        progress = self.progress

        ratio: float | None
        ratio = self.ratio

        remaining_bytes: int | None
        remaining_bytes = self.remaining_bytes

        seeds: int | None
        seeds = self.seeds

        total_bytes: int | None
        total_bytes = self.total_bytes

        tracker_hosts = self.tracker_hosts

        upload_speed: int | None
        upload_speed = self.upload_speed

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "download_speed": download_speed,
                "eta_seconds": eta_seconds,
                "file_names": file_names,
                "name": name,
                "peers": peers,
                "progress": progress,
                "ratio": ratio,
                "remaining_bytes": remaining_bytes,
                "seeds": seeds,
                "total_bytes": total_bytes,
                "tracker_hosts": tracker_hosts,
                "upload_speed": upload_speed,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)

        def _parse_download_speed(data: object) -> int | None:
            if data is None:
                return data
            return cast(int | None, data)

        download_speed = _parse_download_speed(d.pop("download_speed"))

        def _parse_eta_seconds(data: object) -> int | None:
            if data is None:
                return data
            return cast(int | None, data)

        eta_seconds = _parse_eta_seconds(d.pop("eta_seconds"))

        file_names = cast(list[str], d.pop("file_names"))

        def _parse_name(data: object) -> None | str:
            if data is None:
                return data
            return cast(None | str, data)

        name = _parse_name(d.pop("name"))

        def _parse_peers(data: object) -> int | None:
            if data is None:
                return data
            return cast(int | None, data)

        peers = _parse_peers(d.pop("peers"))

        def _parse_progress(data: object) -> float | None:
            if data is None:
                return data
            return cast(float | None, data)

        progress = _parse_progress(d.pop("progress"))

        def _parse_ratio(data: object) -> float | None:
            if data is None:
                return data
            return cast(float | None, data)

        ratio = _parse_ratio(d.pop("ratio"))

        def _parse_remaining_bytes(data: object) -> int | None:
            if data is None:
                return data
            return cast(int | None, data)

        remaining_bytes = _parse_remaining_bytes(d.pop("remaining_bytes"))

        def _parse_seeds(data: object) -> int | None:
            if data is None:
                return data
            return cast(int | None, data)

        seeds = _parse_seeds(d.pop("seeds"))

        def _parse_total_bytes(data: object) -> int | None:
            if data is None:
                return data
            return cast(int | None, data)

        total_bytes = _parse_total_bytes(d.pop("total_bytes"))

        tracker_hosts = cast(list[str], d.pop("tracker_hosts"))

        def _parse_upload_speed(data: object) -> int | None:
            if data is None:
                return data
            return cast(int | None, data)

        upload_speed = _parse_upload_speed(d.pop("upload_speed"))

        download_telemetry_response = cls(
            download_speed=download_speed,
            eta_seconds=eta_seconds,
            file_names=file_names,
            name=name,
            peers=peers,
            progress=progress,
            ratio=ratio,
            remaining_bytes=remaining_bytes,
            seeds=seeds,
            total_bytes=total_bytes,
            tracker_hosts=tracker_hosts,
            upload_speed=upload_speed,
        )

        download_telemetry_response.additional_properties = d
        return download_telemetry_response

    @property
    def additional_keys(self) -> list[str]:
        return list(self.additional_properties.keys())

    def __getitem__(self, key: str) -> Any:
        return self.additional_properties[key]

    def __setitem__(self, key: str, value: Any) -> None:
        self.additional_properties[key] = value

    def __delitem__(self, key: str) -> None:
        del self.additional_properties[key]

    def __contains__(self, key: str) -> bool:
        return key in self.additional_properties

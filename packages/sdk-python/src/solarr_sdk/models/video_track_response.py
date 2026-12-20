from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

T = TypeVar("T", bound="VideoTrackResponse")


@_attrs_define
class VideoTrackResponse:
    """
    Attributes:
        bit_depth (int):
        bitrate (int):
        codec (str):
        codec_tag (str):
        fps (float):
        hdr (str):
        height (int):
        profile (str):
        scan_type (str):
        width (int):
    """

    bit_depth: int
    bitrate: int
    codec: str
    codec_tag: str
    fps: float
    hdr: str
    height: int
    profile: str
    scan_type: str
    width: int
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        bit_depth = self.bit_depth

        bitrate = self.bitrate

        codec = self.codec

        codec_tag = self.codec_tag

        fps = self.fps

        hdr = self.hdr

        height = self.height

        profile = self.profile

        scan_type = self.scan_type

        width = self.width

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "bit_depth": bit_depth,
                "bitrate": bitrate,
                "codec": codec,
                "codec_tag": codec_tag,
                "fps": fps,
                "hdr": hdr,
                "height": height,
                "profile": profile,
                "scan_type": scan_type,
                "width": width,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        bit_depth = d.pop("bit_depth")

        bitrate = d.pop("bitrate")

        codec = d.pop("codec")

        codec_tag = d.pop("codec_tag")

        fps = d.pop("fps")

        hdr = d.pop("hdr")

        height = d.pop("height")

        profile = d.pop("profile")

        scan_type = d.pop("scan_type")

        width = d.pop("width")

        video_track_response = cls(
            bit_depth=bit_depth,
            bitrate=bitrate,
            codec=codec,
            codec_tag=codec_tag,
            fps=fps,
            hdr=hdr,
            height=height,
            profile=profile,
            scan_type=scan_type,
            width=width,
        )

        video_track_response.additional_properties = d
        return video_track_response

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

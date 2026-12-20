from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

T = TypeVar("T", bound="AudioTrackResponse")


@_attrs_define
class AudioTrackResponse:
    """
    Attributes:
        bitrate (int):
        channel_layout (str):
        channels (int):
        codec (str):
        codec_tag (str):
        language (str):
        profile (str):
        title (str):
    """

    bitrate: int
    channel_layout: str
    channels: int
    codec: str
    codec_tag: str
    language: str
    profile: str
    title: str
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        bitrate = self.bitrate

        channel_layout = self.channel_layout

        channels = self.channels

        codec = self.codec

        codec_tag = self.codec_tag

        language = self.language

        profile = self.profile

        title = self.title

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "bitrate": bitrate,
                "channel_layout": channel_layout,
                "channels": channels,
                "codec": codec,
                "codec_tag": codec_tag,
                "language": language,
                "profile": profile,
                "title": title,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        bitrate = d.pop("bitrate")

        channel_layout = d.pop("channel_layout")

        channels = d.pop("channels")

        codec = d.pop("codec")

        codec_tag = d.pop("codec_tag")

        language = d.pop("language")

        profile = d.pop("profile")

        title = d.pop("title")

        audio_track_response = cls(
            bitrate=bitrate,
            channel_layout=channel_layout,
            channels=channels,
            codec=codec,
            codec_tag=codec_tag,
            language=language,
            profile=profile,
            title=title,
        )

        audio_track_response.additional_properties = d
        return audio_track_response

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

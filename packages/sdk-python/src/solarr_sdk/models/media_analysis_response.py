from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

T = TypeVar("T", bound="MediaAnalysisResponse")


@_attrs_define
class MediaAnalysisResponse:
    """*Analyse video files* (ADR-0070); on by default, as upstream.

    Attributes:
        enabled (bool):
        ffprobe (None | str):
    """

    enabled: bool
    ffprobe: None | str
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        enabled = self.enabled

        ffprobe: None | str
        ffprobe = self.ffprobe

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "enabled": enabled,
                "ffprobe": ffprobe,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        enabled = d.pop("enabled")

        def _parse_ffprobe(data: object) -> None | str:
            if data is None:
                return data
            return cast(None | str, data)

        ffprobe = _parse_ffprobe(d.pop("ffprobe"))

        media_analysis_response = cls(
            enabled=enabled,
            ffprobe=ffprobe,
        )

        media_analysis_response.additional_properties = d
        return media_analysis_response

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

from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

if TYPE_CHECKING:
    from ..models.format_verdict_response import FormatVerdictResponse
    from ..models.tested_release_response import TestedReleaseResponse


T = TypeVar("T", bound="FormatTestResponse")


@_attrs_define
class FormatTestResponse:
    """What every stored format said about one release. Nothing is stored.

    Attributes:
        formats (list[FormatVerdictResponse]):
        profile (None | str):
        release (TestedReleaseResponse): The tested title as the parser read it.

            Exactly the attributes a specification is allowed to test, so a reader can
            tell a format that disagrees from a title that parsed unexpectedly.
        score (int | None):
        size (int | None):
        title (str):
    """

    formats: list[FormatVerdictResponse]
    profile: None | str
    release: TestedReleaseResponse
    score: int | None
    size: int | None
    title: str
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        from ..models.format_verdict_response import FormatVerdictResponse  # noqa: PLC0415
        from ..models.tested_release_response import TestedReleaseResponse  # noqa: PLC0415

        formats = []
        for formats_item_data in self.formats:
            formats_item = formats_item_data.to_dict()
            formats.append(formats_item)

        profile: None | str
        profile = self.profile

        release = self.release.to_dict()

        score: int | None
        score = self.score

        size: int | None
        size = self.size

        title = self.title

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "formats": formats,
                "profile": profile,
                "release": release,
                "score": score,
                "size": size,
                "title": title,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.format_verdict_response import FormatVerdictResponse  # noqa: PLC0415
        from ..models.tested_release_response import TestedReleaseResponse  # noqa: PLC0415

        d = dict(src_dict)
        formats = []
        _formats = d.pop("formats")
        for formats_item_data in _formats:
            formats_item = FormatVerdictResponse.from_dict(formats_item_data)

            formats.append(formats_item)

        def _parse_profile(data: object) -> None | str:
            if data is None:
                return data
            return cast(None | str, data)

        profile = _parse_profile(d.pop("profile"))

        release = TestedReleaseResponse.from_dict(d.pop("release"))

        def _parse_score(data: object) -> int | None:
            if data is None:
                return data
            return cast(int | None, data)

        score = _parse_score(d.pop("score"))

        def _parse_size(data: object) -> int | None:
            if data is None:
                return data
            return cast(int | None, data)

        size = _parse_size(d.pop("size"))

        title = d.pop("title")

        format_test_response = cls(
            formats=formats,
            profile=profile,
            release=release,
            score=score,
            size=size,
            title=title,
        )

        format_test_response.additional_properties = d
        return format_test_response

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

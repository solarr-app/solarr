from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

if TYPE_CHECKING:
    from ..models.item_file_part_response import ItemFilePartResponse
    from ..models.revision_response import RevisionResponse


T = TypeVar("T", bound="ItemFileResponse")


@_attrs_define
class ItemFileResponse:
    """The file recorded for one item, as the host filed it.

    Attributes:
        acquisition (None | str):
        format_score (int):
        incomplete (bool):
        item (str):
        parts (list[ItemFilePartResponse]):
        path (str):
        quality (str):
        release_title (str):
        revision (RevisionResponse): PROPER/REPACK/REAL standing of one file or release.
        size (int | None):
        target (str):
    """

    acquisition: None | str
    format_score: int
    incomplete: bool
    item: str
    parts: list[ItemFilePartResponse]
    path: str
    quality: str
    release_title: str
    revision: RevisionResponse
    size: int | None
    target: str
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        from ..models.item_file_part_response import ItemFilePartResponse  # noqa: PLC0415
        from ..models.revision_response import RevisionResponse  # noqa: PLC0415

        acquisition: None | str
        acquisition = self.acquisition

        format_score = self.format_score

        incomplete = self.incomplete

        item = self.item

        parts = []
        for parts_item_data in self.parts:
            parts_item = parts_item_data.to_dict()
            parts.append(parts_item)

        path = self.path

        quality = self.quality

        release_title = self.release_title

        revision = self.revision.to_dict()

        size: int | None
        size = self.size

        target = self.target

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "acquisition": acquisition,
                "format_score": format_score,
                "incomplete": incomplete,
                "item": item,
                "parts": parts,
                "path": path,
                "quality": quality,
                "release_title": release_title,
                "revision": revision,
                "size": size,
                "target": target,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.item_file_part_response import ItemFilePartResponse  # noqa: PLC0415
        from ..models.revision_response import RevisionResponse  # noqa: PLC0415

        d = dict(src_dict)

        def _parse_acquisition(data: object) -> None | str:
            if data is None:
                return data
            return cast(None | str, data)

        acquisition = _parse_acquisition(d.pop("acquisition"))

        format_score = d.pop("format_score")

        incomplete = d.pop("incomplete")

        item = d.pop("item")

        parts = []
        _parts = d.pop("parts")
        for parts_item_data in _parts:
            parts_item = ItemFilePartResponse.from_dict(parts_item_data)

            parts.append(parts_item)

        path = d.pop("path")

        quality = d.pop("quality")

        release_title = d.pop("release_title")

        revision = RevisionResponse.from_dict(d.pop("revision"))

        def _parse_size(data: object) -> int | None:
            if data is None:
                return data
            return cast(int | None, data)

        size = _parse_size(d.pop("size"))

        target = d.pop("target")

        item_file_response = cls(
            acquisition=acquisition,
            format_score=format_score,
            incomplete=incomplete,
            item=item,
            parts=parts,
            path=path,
            quality=quality,
            release_title=release_title,
            revision=revision,
            size=size,
            target=target,
        )

        item_file_response.additional_properties = d
        return item_file_response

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

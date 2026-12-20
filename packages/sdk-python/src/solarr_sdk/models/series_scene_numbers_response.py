from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

if TYPE_CHECKING:
    from ..models.scene_number_response import SceneNumberResponse


T = TypeVar("T", bound="SeriesSceneNumbersResponse")


@_attrs_define
class SeriesSceneNumbersResponse:
    """
    Attributes:
        key (str):
        scene_numbers (list[SceneNumberResponse]):
    """

    key: str
    scene_numbers: list[SceneNumberResponse]
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        from ..models.scene_number_response import SceneNumberResponse  # noqa: PLC0415

        key = self.key

        scene_numbers = []
        for scene_numbers_item_data in self.scene_numbers:
            scene_numbers_item = scene_numbers_item_data.to_dict()
            scene_numbers.append(scene_numbers_item)

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "key": key,
                "scene_numbers": scene_numbers,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.scene_number_response import SceneNumberResponse  # noqa: PLC0415

        d = dict(src_dict)
        key = d.pop("key")

        scene_numbers = []
        _scene_numbers = d.pop("scene_numbers")
        for scene_numbers_item_data in _scene_numbers:
            scene_numbers_item = SceneNumberResponse.from_dict(scene_numbers_item_data)

            scene_numbers.append(scene_numbers_item)

        series_scene_numbers_response = cls(
            key=key,
            scene_numbers=scene_numbers,
        )

        series_scene_numbers_response.additional_properties = d
        return series_scene_numbers_response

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

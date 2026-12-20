from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

if TYPE_CHECKING:
    from ..models.specification_response import SpecificationResponse


T = TypeVar("T", bound="CustomFormatResponse")


@_attrs_define
class CustomFormatResponse:
    """One named test over releases, scored per profile.

    ``media_kinds`` are the media kinds whose releases it judges; empty is every
    kind.

        Attributes:
            enabled (bool):
            id (int | None):
            include_when_renaming (bool):
            key (str):
            media_kinds (list[str]):
            name (str):
            specifications (list[SpecificationResponse]):
    """

    enabled: bool
    id: int | None
    include_when_renaming: bool
    key: str
    media_kinds: list[str]
    name: str
    specifications: list[SpecificationResponse]
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        from ..models.specification_response import SpecificationResponse  # noqa: PLC0415

        enabled = self.enabled

        id: int | None
        id = self.id

        include_when_renaming = self.include_when_renaming

        key = self.key

        media_kinds = self.media_kinds

        name = self.name

        specifications = []
        for specifications_item_data in self.specifications:
            specifications_item = specifications_item_data.to_dict()
            specifications.append(specifications_item)

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "enabled": enabled,
                "id": id,
                "include_when_renaming": include_when_renaming,
                "key": key,
                "media_kinds": media_kinds,
                "name": name,
                "specifications": specifications,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.specification_response import SpecificationResponse  # noqa: PLC0415

        d = dict(src_dict)
        enabled = d.pop("enabled")

        def _parse_id(data: object) -> int | None:
            if data is None:
                return data
            return cast(int | None, data)

        id = _parse_id(d.pop("id"))

        include_when_renaming = d.pop("include_when_renaming")

        key = d.pop("key")

        media_kinds = cast(list[str], d.pop("media_kinds"))

        name = d.pop("name")

        specifications = []
        _specifications = d.pop("specifications")
        for specifications_item_data in _specifications:
            specifications_item = SpecificationResponse.from_dict(
                specifications_item_data
            )

            specifications.append(specifications_item)

        custom_format_response = cls(
            enabled=enabled,
            id=id,
            include_when_renaming=include_when_renaming,
            key=key,
            media_kinds=media_kinds,
            name=name,
            specifications=specifications,
        )

        custom_format_response.additional_properties = d
        return custom_format_response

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

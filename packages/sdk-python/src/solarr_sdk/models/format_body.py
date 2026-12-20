from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

if TYPE_CHECKING:
    from ..models.specification_body import SpecificationBody


T = TypeVar("T", bound="FormatBody")


@_attrs_define
class FormatBody:
    """
    Attributes:
        name (str):
        specifications (list[SpecificationBody]):
        enabled (bool | Unset):  Default: True.
        include_when_renaming (bool | Unset):  Default: False.
        key (None | str | Unset):
        media_kinds (list[str] | None | Unset):
    """

    name: str
    specifications: list[SpecificationBody]
    enabled: bool | Unset = True
    include_when_renaming: bool | Unset = False
    key: None | str | Unset = UNSET
    media_kinds: list[str] | None | Unset = UNSET
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        from ..models.specification_body import SpecificationBody  # noqa: PLC0415

        name = self.name

        specifications = []
        for specifications_item_data in self.specifications:
            specifications_item = specifications_item_data.to_dict()
            specifications.append(specifications_item)

        enabled = self.enabled

        include_when_renaming = self.include_when_renaming

        key: None | str | Unset
        if isinstance(self.key, Unset):
            key = UNSET
        else:
            key = self.key

        media_kinds: list[str] | None | Unset
        if isinstance(self.media_kinds, Unset):
            media_kinds = UNSET
        elif isinstance(self.media_kinds, list):
            media_kinds = self.media_kinds

        else:
            media_kinds = self.media_kinds

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "name": name,
                "specifications": specifications,
            }
        )
        if enabled is not UNSET:
            field_dict["enabled"] = enabled
        if include_when_renaming is not UNSET:
            field_dict["include_when_renaming"] = include_when_renaming
        if key is not UNSET:
            field_dict["key"] = key
        if media_kinds is not UNSET:
            field_dict["media_kinds"] = media_kinds

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.specification_body import SpecificationBody  # noqa: PLC0415

        d = dict(src_dict)
        name = d.pop("name")

        specifications = []
        _specifications = d.pop("specifications")
        for specifications_item_data in _specifications:
            specifications_item = SpecificationBody.from_dict(specifications_item_data)

            specifications.append(specifications_item)

        enabled = d.pop("enabled", UNSET)

        include_when_renaming = d.pop("include_when_renaming", UNSET)

        def _parse_key(data: object) -> None | str | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(None | str | Unset, data)

        key = _parse_key(d.pop("key", UNSET))

        def _parse_media_kinds(data: object) -> list[str] | None | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            try:
                if not isinstance(data, list):
                    raise TypeError()
                media_kinds_type_0 = cast(list[str], data)

                return media_kinds_type_0
            except (TypeError, ValueError, AttributeError, KeyError):
                pass
            return cast(list[str] | None | Unset, data)

        media_kinds = _parse_media_kinds(d.pop("media_kinds", UNSET))

        format_body = cls(
            name=name,
            specifications=specifications,
            enabled=enabled,
            include_when_renaming=include_when_renaming,
            key=key,
            media_kinds=media_kinds,
        )

        format_body.additional_properties = d
        return format_body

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

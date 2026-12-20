from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

if TYPE_CHECKING:
    from ..models.specification_loss_response import SpecificationLossResponse
    from ..models.specification_response import SpecificationResponse


T = TypeVar("T", bound="TranslatedFormatResponse")


@_attrs_define
class TranslatedFormatResponse:
    """What one document would become, decided without writing anything.

    ``specifications`` is in the native shape the ordinary per-format write
    accepts, so a caller can show this preview and then store exactly what it
    showed, rather than re-sending the document and trusting it to translate
    the same way twice.

    ``conflict`` is not a failure. It says a format is already stored under
    this key, which is the fact a preview has to surface: the caller decides
    whether that means replace, rename or skip, and nothing in the document
    itself can tell a re-imported guide apart from a name two applications
    happen to share.

        Attributes:
            conflict (bool):
            enabled (bool):
            include_when_renaming (bool):
            key (str):
            losses (list[SpecificationLossResponse]):
            name (str):
            specifications (list[SpecificationResponse]):
    """

    conflict: bool
    enabled: bool
    include_when_renaming: bool
    key: str
    losses: list[SpecificationLossResponse]
    name: str
    specifications: list[SpecificationResponse]
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        from ..models.specification_loss_response import SpecificationLossResponse  # noqa: PLC0415
        from ..models.specification_response import SpecificationResponse  # noqa: PLC0415

        conflict = self.conflict

        enabled = self.enabled

        include_when_renaming = self.include_when_renaming

        key = self.key

        losses = []
        for losses_item_data in self.losses:
            losses_item = losses_item_data.to_dict()
            losses.append(losses_item)

        name = self.name

        specifications = []
        for specifications_item_data in self.specifications:
            specifications_item = specifications_item_data.to_dict()
            specifications.append(specifications_item)

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "conflict": conflict,
                "enabled": enabled,
                "include_when_renaming": include_when_renaming,
                "key": key,
                "losses": losses,
                "name": name,
                "specifications": specifications,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.specification_loss_response import SpecificationLossResponse  # noqa: PLC0415
        from ..models.specification_response import SpecificationResponse  # noqa: PLC0415

        d = dict(src_dict)
        conflict = d.pop("conflict")

        enabled = d.pop("enabled")

        include_when_renaming = d.pop("include_when_renaming")

        key = d.pop("key")

        losses = []
        _losses = d.pop("losses")
        for losses_item_data in _losses:
            losses_item = SpecificationLossResponse.from_dict(losses_item_data)

            losses.append(losses_item)

        name = d.pop("name")

        specifications = []
        _specifications = d.pop("specifications")
        for specifications_item_data in _specifications:
            specifications_item = SpecificationResponse.from_dict(
                specifications_item_data
            )

            specifications.append(specifications_item)

        translated_format_response = cls(
            conflict=conflict,
            enabled=enabled,
            include_when_renaming=include_when_renaming,
            key=key,
            losses=losses,
            name=name,
            specifications=specifications,
        )

        translated_format_response.additional_properties = d
        return translated_format_response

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

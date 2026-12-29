from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

T = TypeVar("T", bound="MediaKindResponse")


@_attrs_define
class MediaKindResponse:
    """One media kind the host runs: the owner its titles are filed under.

    Attributes:
        acquisition_enabled (bool):
        enabled (bool):
        id (str):
        optional (bool):
        presentation_kind (str):
        quality_domain (str):
    """

    acquisition_enabled: bool
    enabled: bool
    id: str
    optional: bool
    presentation_kind: str
    quality_domain: str
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        acquisition_enabled = self.acquisition_enabled

        enabled = self.enabled

        id = self.id

        optional = self.optional

        presentation_kind = self.presentation_kind

        quality_domain = self.quality_domain

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "acquisition_enabled": acquisition_enabled,
                "enabled": enabled,
                "id": id,
                "optional": optional,
                "presentation_kind": presentation_kind,
                "quality_domain": quality_domain,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        acquisition_enabled = d.pop("acquisition_enabled")

        enabled = d.pop("enabled")

        id = d.pop("id")

        optional = d.pop("optional")

        presentation_kind = d.pop("presentation_kind")

        quality_domain = d.pop("quality_domain")

        media_kind_response = cls(
            acquisition_enabled=acquisition_enabled,
            enabled=enabled,
            id=id,
            optional=optional,
            presentation_kind=presentation_kind,
            quality_domain=quality_domain,
        )

        media_kind_response.additional_properties = d
        return media_kind_response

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

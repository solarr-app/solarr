from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

if TYPE_CHECKING:
    from ..models.file_organization_target_body import FileOrganizationTargetBody


T = TypeVar("T", bound="FileOrganizationPreviewBody")


@_attrs_define
class FileOrganizationPreviewBody:
    """
    Attributes:
        target (FileOrganizationTargetBody):
    """

    target: FileOrganizationTargetBody
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        from ..models.file_organization_target_body import FileOrganizationTargetBody  # noqa: PLC0415

        target = self.target.to_dict()

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "target": target,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.file_organization_target_body import FileOrganizationTargetBody  # noqa: PLC0415

        d = dict(src_dict)
        target = FileOrganizationTargetBody.from_dict(d.pop("target"))

        file_organization_preview_body = cls(
            target=target,
        )

        file_organization_preview_body.additional_properties = d
        return file_organization_preview_body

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

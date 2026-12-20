from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

if TYPE_CHECKING:
    from ..models.file_organization_operation_response import (
        FileOrganizationOperationResponse,
    )


T = TypeVar("T", bound="FileOrganizationOperationsResponse")


@_attrs_define
class FileOrganizationOperationsResponse:
    """
    Attributes:
        operations (list[FileOrganizationOperationResponse]):
    """

    operations: list[FileOrganizationOperationResponse]
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        from ..models.file_organization_operation_response import (
            FileOrganizationOperationResponse,  # noqa: PLC0415
        )

        operations = []
        for operations_item_data in self.operations:
            operations_item = operations_item_data.to_dict()
            operations.append(operations_item)

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "operations": operations,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.file_organization_operation_response import (
            FileOrganizationOperationResponse,  # noqa: PLC0415
        )

        d = dict(src_dict)
        operations = []
        _operations = d.pop("operations")
        for operations_item_data in _operations:
            operations_item = FileOrganizationOperationResponse.from_dict(
                operations_item_data
            )

            operations.append(operations_item)

        file_organization_operations_response = cls(
            operations=operations,
        )

        file_organization_operations_response.additional_properties = d
        return file_organization_operations_response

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

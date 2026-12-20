from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

if TYPE_CHECKING:
    from ..models.duplicate_transfer_response import DuplicateTransferResponse


T = TypeVar("T", bound="DuplicateReconciliationResponse")


@_attrs_define
class DuplicateReconciliationResponse:
    """Transfers held by more than one acquisition: merged, or left because they differ.

    Attributes:
        applied (bool):
        conflicts (list[DuplicateTransferResponse]):
        groups (list[DuplicateTransferResponse]):
    """

    applied: bool
    conflicts: list[DuplicateTransferResponse]
    groups: list[DuplicateTransferResponse]
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        from ..models.duplicate_transfer_response import DuplicateTransferResponse  # noqa: PLC0415

        applied = self.applied

        conflicts = []
        for conflicts_item_data in self.conflicts:
            conflicts_item = conflicts_item_data.to_dict()
            conflicts.append(conflicts_item)

        groups = []
        for groups_item_data in self.groups:
            groups_item = groups_item_data.to_dict()
            groups.append(groups_item)

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "applied": applied,
                "conflicts": conflicts,
                "groups": groups,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.duplicate_transfer_response import DuplicateTransferResponse  # noqa: PLC0415

        d = dict(src_dict)
        applied = d.pop("applied")

        conflicts = []
        _conflicts = d.pop("conflicts")
        for conflicts_item_data in _conflicts:
            conflicts_item = DuplicateTransferResponse.from_dict(conflicts_item_data)

            conflicts.append(conflicts_item)

        groups = []
        _groups = d.pop("groups")
        for groups_item_data in _groups:
            groups_item = DuplicateTransferResponse.from_dict(groups_item_data)

            groups.append(groups_item)

        duplicate_reconciliation_response = cls(
            applied=applied,
            conflicts=conflicts,
            groups=groups,
        )

        duplicate_reconciliation_response.additional_properties = d
        return duplicate_reconciliation_response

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

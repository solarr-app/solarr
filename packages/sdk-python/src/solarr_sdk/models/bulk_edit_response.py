from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

if TYPE_CHECKING:
    from ..models.bulk_edit_outcome_response import BulkEditOutcomeResponse


T = TypeVar("T", bound="BulkEditResponse")


@_attrs_define
class BulkEditResponse:
    """Every target's outcome from one bulk edit, applied or not.

    Attributes:
        applied (int):
        failed (int):
        outcomes (list[BulkEditOutcomeResponse]):
    """

    applied: int
    failed: int
    outcomes: list[BulkEditOutcomeResponse]
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        from ..models.bulk_edit_outcome_response import BulkEditOutcomeResponse  # noqa: PLC0415

        applied = self.applied

        failed = self.failed

        outcomes = []
        for outcomes_item_data in self.outcomes:
            outcomes_item = outcomes_item_data.to_dict()
            outcomes.append(outcomes_item)

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "applied": applied,
                "failed": failed,
                "outcomes": outcomes,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.bulk_edit_outcome_response import BulkEditOutcomeResponse  # noqa: PLC0415

        d = dict(src_dict)
        applied = d.pop("applied")

        failed = d.pop("failed")

        outcomes = []
        _outcomes = d.pop("outcomes")
        for outcomes_item_data in _outcomes:
            outcomes_item = BulkEditOutcomeResponse.from_dict(outcomes_item_data)

            outcomes.append(outcomes_item)

        bulk_edit_response = cls(
            applied=applied,
            failed=failed,
            outcomes=outcomes,
        )

        bulk_edit_response.additional_properties = d
        return bulk_edit_response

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

from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

if TYPE_CHECKING:
    from ..models.target_removal_outcome_response import TargetRemovalOutcomeResponse


T = TypeVar("T", bound="BulkRemovalResponse")


@_attrs_define
class BulkRemovalResponse:
    """Every target's outcome from one Library removal decision.

    Attributes:
        failed (int):
        outcomes (list[TargetRemovalOutcomeResponse]):
        removed (int):
    """

    failed: int
    outcomes: list[TargetRemovalOutcomeResponse]
    removed: int
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        from ..models.target_removal_outcome_response import (
            TargetRemovalOutcomeResponse,  # noqa: PLC0415
        )

        failed = self.failed

        outcomes = []
        for outcomes_item_data in self.outcomes:
            outcomes_item = outcomes_item_data.to_dict()
            outcomes.append(outcomes_item)

        removed = self.removed

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "failed": failed,
                "outcomes": outcomes,
                "removed": removed,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.target_removal_outcome_response import (
            TargetRemovalOutcomeResponse,  # noqa: PLC0415
        )

        d = dict(src_dict)
        failed = d.pop("failed")

        outcomes = []
        _outcomes = d.pop("outcomes")
        for outcomes_item_data in _outcomes:
            outcomes_item = TargetRemovalOutcomeResponse.from_dict(outcomes_item_data)

            outcomes.append(outcomes_item)

        removed = d.pop("removed")

        bulk_removal_response = cls(
            failed=failed,
            outcomes=outcomes,
            removed=removed,
        )

        bulk_removal_response.additional_properties = d
        return bulk_removal_response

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

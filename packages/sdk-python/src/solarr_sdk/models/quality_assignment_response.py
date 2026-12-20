from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

if TYPE_CHECKING:
    from ..models.quality_profile_response import QualityProfileResponse


T = TypeVar("T", bound="QualityAssignmentResponse")


@_attrs_define
class QualityAssignmentResponse:
    """What profile a target uses, and whether that was chosen or inherited.

    Attributes:
        assigned (None | str):
        effective (QualityProfileResponse): One media-kind-blind selection policy over quality definitions.
        target (str):
    """

    assigned: None | str
    effective: QualityProfileResponse
    target: str
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        from ..models.quality_profile_response import QualityProfileResponse  # noqa: PLC0415

        assigned: None | str
        assigned = self.assigned

        effective = self.effective.to_dict()

        target = self.target

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "assigned": assigned,
                "effective": effective,
                "target": target,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.quality_profile_response import QualityProfileResponse  # noqa: PLC0415

        d = dict(src_dict)

        def _parse_assigned(data: object) -> None | str:
            if data is None:
                return data
            return cast(None | str, data)

        assigned = _parse_assigned(d.pop("assigned"))

        effective = QualityProfileResponse.from_dict(d.pop("effective"))

        target = d.pop("target")

        quality_assignment_response = cls(
            assigned=assigned,
            effective=effective,
            target=target,
        )

        quality_assignment_response.additional_properties = d
        return quality_assignment_response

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

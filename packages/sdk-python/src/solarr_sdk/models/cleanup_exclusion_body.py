from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

if TYPE_CHECKING:
    from ..models.cleanup_target_body import CleanupTargetBody


T = TypeVar("T", bound="CleanupExclusionBody")


@_attrs_define
class CleanupExclusionBody:
    """
    Attributes:
        excluded (bool):
        target (CleanupTargetBody):
    """

    excluded: bool
    target: CleanupTargetBody
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        from ..models.cleanup_target_body import CleanupTargetBody  # noqa: PLC0415

        excluded = self.excluded

        target = self.target.to_dict()

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "excluded": excluded,
                "target": target,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.cleanup_target_body import CleanupTargetBody  # noqa: PLC0415

        d = dict(src_dict)
        excluded = d.pop("excluded")

        target = CleanupTargetBody.from_dict(d.pop("target"))

        cleanup_exclusion_body = cls(
            excluded=excluded,
            target=target,
        )

        cleanup_exclusion_body.additional_properties = d
        return cleanup_exclusion_body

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

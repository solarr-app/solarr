from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

if TYPE_CHECKING:
    from ..models.item_file_response import ItemFileResponse


T = TypeVar("T", bound="CutoffUnmetResponse")


@_attrs_define
class CutoffUnmetResponse:
    """One monitored item whose file does not meet its profile's cutoff, or is missing.

    Attributes:
        item (str):
        present (ItemFileResponse | None):
        profile (str):
        reason (str):
        target (str):
    """

    item: str
    present: ItemFileResponse | None
    profile: str
    reason: str
    target: str
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        from ..models.item_file_response import ItemFileResponse  # noqa: PLC0415

        item = self.item

        present: dict[str, Any] | None
        if isinstance(self.present, ItemFileResponse):
            present = self.present.to_dict()
        else:
            present = self.present

        profile = self.profile

        reason = self.reason

        target = self.target

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "item": item,
                "present": present,
                "profile": profile,
                "reason": reason,
                "target": target,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.item_file_response import ItemFileResponse  # noqa: PLC0415

        d = dict(src_dict)
        item = d.pop("item")

        def _parse_present(data: object) -> ItemFileResponse | None:
            if data is None:
                return data
            try:
                if not isinstance(data, dict):
                    raise TypeError()
                present_type_0 = ItemFileResponse.from_dict(data)

                return present_type_0
            except (TypeError, ValueError, AttributeError, KeyError):
                pass
            return cast(ItemFileResponse | None, data)

        present = _parse_present(d.pop("present"))

        profile = d.pop("profile")

        reason = d.pop("reason")

        target = d.pop("target")

        cutoff_unmet_response = cls(
            item=item,
            present=present,
            profile=profile,
            reason=reason,
            target=target,
        )

        cutoff_unmet_response.additional_properties = d
        return cutoff_unmet_response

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

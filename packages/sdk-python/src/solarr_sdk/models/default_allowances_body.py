from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

if TYPE_CHECKING:
    from ..models.default_allowance_body import DefaultAllowanceBody


T = TypeVar("T", bound="DefaultAllowancesBody")


@_attrs_define
class DefaultAllowancesBody:
    """Batch update of host-wide default request allowances.

    Attributes:
        allowances (list[DefaultAllowanceBody]):
    """

    allowances: list[DefaultAllowanceBody]

    def to_dict(self) -> dict[str, Any]:
        from ..models.default_allowance_body import DefaultAllowanceBody  # noqa: PLC0415

        allowances = []
        for allowances_item_data in self.allowances:
            allowances_item = allowances_item_data.to_dict()
            allowances.append(allowances_item)

        field_dict: dict[str, Any] = {}

        field_dict.update(
            {
                "allowances": allowances,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.default_allowance_body import DefaultAllowanceBody  # noqa: PLC0415

        d = dict(src_dict)
        allowances = []
        _allowances = d.pop("allowances")
        for allowances_item_data in _allowances:
            allowances_item = DefaultAllowanceBody.from_dict(allowances_item_data)

            allowances.append(allowances_item)

        default_allowances_body = cls(
            allowances=allowances,
        )

        return default_allowances_body

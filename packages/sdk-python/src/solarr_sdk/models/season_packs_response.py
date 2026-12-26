from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..models.pack_upgrade_mode import PackUpgradeMode, check_pack_upgrade_mode
from ..types import UNSET, Unset

T = TypeVar("T", bound="SeasonPacksResponse")


@_attrs_define
class SeasonPacksResponse:
    """How much of a season pack must be new or better for an automatic grab (ADR-0085).

    Attributes:
        threshold (int):
        upgrade (PackUpgradeMode): How many of a pack's items it must add or improve.
    """

    threshold: int
    upgrade: PackUpgradeMode
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        threshold = self.threshold

        upgrade: str = self.upgrade

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "threshold": threshold,
                "upgrade": upgrade,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        threshold = d.pop("threshold")

        upgrade = check_pack_upgrade_mode(d.pop("upgrade"))

        season_packs_response = cls(
            threshold=threshold,
            upgrade=upgrade,
        )

        season_packs_response.additional_properties = d
        return season_packs_response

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

from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

if TYPE_CHECKING:
    from ..models.removed_series_alias_response import RemovedSeriesAliasResponse
    from ..models.series_alias_response import SeriesAliasResponse


T = TypeVar("T", bound="SeriesAliasesResponse")


@_attrs_define
class SeriesAliasesResponse:
    """
    Attributes:
        aliases (list[SeriesAliasResponse]):
        key (str):
        removed (list[RemovedSeriesAliasResponse]):
    """

    aliases: list[SeriesAliasResponse]
    key: str
    removed: list[RemovedSeriesAliasResponse]
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        from ..models.removed_series_alias_response import RemovedSeriesAliasResponse  # noqa: PLC0415
        from ..models.series_alias_response import SeriesAliasResponse  # noqa: PLC0415

        aliases = []
        for aliases_item_data in self.aliases:
            aliases_item = aliases_item_data.to_dict()
            aliases.append(aliases_item)

        key = self.key

        removed = []
        for removed_item_data in self.removed:
            removed_item = removed_item_data.to_dict()
            removed.append(removed_item)

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "aliases": aliases,
                "key": key,
                "removed": removed,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.removed_series_alias_response import RemovedSeriesAliasResponse  # noqa: PLC0415
        from ..models.series_alias_response import SeriesAliasResponse  # noqa: PLC0415

        d = dict(src_dict)
        aliases = []
        _aliases = d.pop("aliases")
        for aliases_item_data in _aliases:
            aliases_item = SeriesAliasResponse.from_dict(aliases_item_data)

            aliases.append(aliases_item)

        key = d.pop("key")

        removed = []
        _removed = d.pop("removed")
        for removed_item_data in _removed:
            removed_item = RemovedSeriesAliasResponse.from_dict(removed_item_data)

            removed.append(removed_item)

        series_aliases_response = cls(
            aliases=aliases,
            key=key,
            removed=removed,
        )

        series_aliases_response.additional_properties = d
        return series_aliases_response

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

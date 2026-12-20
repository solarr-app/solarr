from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

if TYPE_CHECKING:
    from ..models.item_group_response import ItemGroupResponse


T = TypeVar("T", bound="ManualImportCandidateResponse")


@_attrs_define
class ManualImportCandidateResponse:
    """One library target's preferred reading of a scanned file (ADR-0047).

    Attributes:
        group (ItemGroupResponse | None):
        item_keys (list[str]):
        item_labels (list[str]):
        item_summary (str):
        key (str):
        kind (str):
        owner (str):
        target (str):
        title (str):
        year (int | None):
    """

    group: ItemGroupResponse | None
    item_keys: list[str]
    item_labels: list[str]
    item_summary: str
    key: str
    kind: str
    owner: str
    target: str
    title: str
    year: int | None
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        from ..models.item_group_response import ItemGroupResponse  # noqa: PLC0415

        group: dict[str, Any] | None
        if isinstance(self.group, ItemGroupResponse):
            group = self.group.to_dict()
        else:
            group = self.group

        item_keys = self.item_keys

        item_labels = self.item_labels

        item_summary = self.item_summary

        key = self.key

        kind = self.kind

        owner = self.owner

        target = self.target

        title = self.title

        year: int | None
        year = self.year

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "group": group,
                "item_keys": item_keys,
                "item_labels": item_labels,
                "item_summary": item_summary,
                "key": key,
                "kind": kind,
                "owner": owner,
                "target": target,
                "title": title,
                "year": year,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.item_group_response import ItemGroupResponse  # noqa: PLC0415

        d = dict(src_dict)

        def _parse_group(data: object) -> ItemGroupResponse | None:
            if data is None:
                return data
            try:
                if not isinstance(data, dict):
                    raise TypeError()
                group_type_0 = ItemGroupResponse.from_dict(data)

                return group_type_0
            except (TypeError, ValueError, AttributeError, KeyError):
                pass
            return cast(ItemGroupResponse | None, data)

        group = _parse_group(d.pop("group"))

        item_keys = cast(list[str], d.pop("item_keys"))

        item_labels = cast(list[str], d.pop("item_labels"))

        item_summary = d.pop("item_summary")

        key = d.pop("key")

        kind = d.pop("kind")

        owner = d.pop("owner")

        target = d.pop("target")

        title = d.pop("title")

        def _parse_year(data: object) -> int | None:
            if data is None:
                return data
            return cast(int | None, data)

        year = _parse_year(d.pop("year"))

        manual_import_candidate_response = cls(
            group=group,
            item_keys=item_keys,
            item_labels=item_labels,
            item_summary=item_summary,
            key=key,
            kind=kind,
            owner=owner,
            target=target,
            title=title,
            year=year,
        )

        manual_import_candidate_response.additional_properties = d
        return manual_import_candidate_response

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

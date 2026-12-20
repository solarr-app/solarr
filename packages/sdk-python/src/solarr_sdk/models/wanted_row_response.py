from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

if TYPE_CHECKING:
    from ..models.item_file_response import ItemFileResponse
    from ..models.item_group_response import ItemGroupResponse


T = TypeVar("T", bound="WantedRowResponse")


@_attrs_define
class WantedRowResponse:
    """One item the host still wants a file for, and why.

    The reason is the point of the row: "no file is present" and "the present
    file is below the cutoff" are different work, and a list that only says an
    item is wanted leaves a person to open every target to find out which.

        Attributes:
            dated (None | str):
            group (ItemGroupResponse | None):
            item (str):
            key (str):
            kind (str):
            label (str):
            name (None | str):
            owner (str):
            present (ItemFileResponse | None):
            profile (str):
            reason (str):
            target (str):
            title (str):
    """

    dated: None | str
    group: ItemGroupResponse | None
    item: str
    key: str
    kind: str
    label: str
    name: None | str
    owner: str
    present: ItemFileResponse | None
    profile: str
    reason: str
    target: str
    title: str
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        from ..models.item_file_response import ItemFileResponse  # noqa: PLC0415
        from ..models.item_group_response import ItemGroupResponse  # noqa: PLC0415

        dated: None | str
        dated = self.dated

        group: dict[str, Any] | None
        if isinstance(self.group, ItemGroupResponse):
            group = self.group.to_dict()
        else:
            group = self.group

        item = self.item

        key = self.key

        kind = self.kind

        label = self.label

        name: None | str
        name = self.name

        owner = self.owner

        present: dict[str, Any] | None
        if isinstance(self.present, ItemFileResponse):
            present = self.present.to_dict()
        else:
            present = self.present

        profile = self.profile

        reason = self.reason

        target = self.target

        title = self.title

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "dated": dated,
                "group": group,
                "item": item,
                "key": key,
                "kind": kind,
                "label": label,
                "name": name,
                "owner": owner,
                "present": present,
                "profile": profile,
                "reason": reason,
                "target": target,
                "title": title,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.item_file_response import ItemFileResponse  # noqa: PLC0415
        from ..models.item_group_response import ItemGroupResponse  # noqa: PLC0415

        d = dict(src_dict)

        def _parse_dated(data: object) -> None | str:
            if data is None:
                return data
            return cast(None | str, data)

        dated = _parse_dated(d.pop("dated"))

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

        item = d.pop("item")

        key = d.pop("key")

        kind = d.pop("kind")

        label = d.pop("label")

        def _parse_name(data: object) -> None | str:
            if data is None:
                return data
            return cast(None | str, data)

        name = _parse_name(d.pop("name"))

        owner = d.pop("owner")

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

        title = d.pop("title")

        wanted_row_response = cls(
            dated=dated,
            group=group,
            item=item,
            key=key,
            kind=kind,
            label=label,
            name=name,
            owner=owner,
            present=present,
            profile=profile,
            reason=reason,
            target=target,
            title=title,
        )

        wanted_row_response.additional_properties = d
        return wanted_row_response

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

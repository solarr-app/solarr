from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

if TYPE_CHECKING:
    from ..models.item_file_response import ItemFileResponse
    from ..models.item_group_response import ItemGroupResponse
    from ..models.queue_row_response import QueueRowResponse


T = TypeVar("T", bound="ItemRowResponse")


@_attrs_define
class ItemRowResponse:
    """One item of one target, joined to its file and its acquisition.

    Attributes:
        acquisition (None | QueueRowResponse):
        dated (None | str):
        file (ItemFileResponse | None):
        group (ItemGroupResponse | None):
        key (str):
        label (str):
        monitored (bool | None):
        name (None | str):
        ordering (list[int]):
        unreleased (bool):
        wanted_reason (None | str):
    """

    acquisition: None | QueueRowResponse
    dated: None | str
    file: ItemFileResponse | None
    group: ItemGroupResponse | None
    key: str
    label: str
    monitored: bool | None
    name: None | str
    ordering: list[int]
    unreleased: bool
    wanted_reason: None | str
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        from ..models.item_file_response import ItemFileResponse  # noqa: PLC0415
        from ..models.item_group_response import ItemGroupResponse  # noqa: PLC0415
        from ..models.queue_row_response import QueueRowResponse  # noqa: PLC0415

        acquisition: dict[str, Any] | None
        if isinstance(self.acquisition, QueueRowResponse):
            acquisition = self.acquisition.to_dict()
        else:
            acquisition = self.acquisition

        dated: None | str
        dated = self.dated

        file: dict[str, Any] | None
        if isinstance(self.file, ItemFileResponse):
            file = self.file.to_dict()
        else:
            file = self.file

        group: dict[str, Any] | None
        if isinstance(self.group, ItemGroupResponse):
            group = self.group.to_dict()
        else:
            group = self.group

        key = self.key

        label = self.label

        monitored: bool | None
        monitored = self.monitored

        name: None | str
        name = self.name

        ordering = self.ordering

        unreleased = self.unreleased

        wanted_reason: None | str
        wanted_reason = self.wanted_reason

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "acquisition": acquisition,
                "dated": dated,
                "file": file,
                "group": group,
                "key": key,
                "label": label,
                "monitored": monitored,
                "name": name,
                "ordering": ordering,
                "unreleased": unreleased,
                "wanted_reason": wanted_reason,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.item_file_response import ItemFileResponse  # noqa: PLC0415
        from ..models.item_group_response import ItemGroupResponse  # noqa: PLC0415
        from ..models.queue_row_response import QueueRowResponse  # noqa: PLC0415

        d = dict(src_dict)

        def _parse_acquisition(data: object) -> None | QueueRowResponse:
            if data is None:
                return data
            try:
                if not isinstance(data, dict):
                    raise TypeError()
                acquisition_type_0 = QueueRowResponse.from_dict(data)

                return acquisition_type_0
            except (TypeError, ValueError, AttributeError, KeyError):
                pass
            return cast(None | QueueRowResponse, data)

        acquisition = _parse_acquisition(d.pop("acquisition"))

        def _parse_dated(data: object) -> None | str:
            if data is None:
                return data
            return cast(None | str, data)

        dated = _parse_dated(d.pop("dated"))

        def _parse_file(data: object) -> ItemFileResponse | None:
            if data is None:
                return data
            try:
                if not isinstance(data, dict):
                    raise TypeError()
                file_type_0 = ItemFileResponse.from_dict(data)

                return file_type_0
            except (TypeError, ValueError, AttributeError, KeyError):
                pass
            return cast(ItemFileResponse | None, data)

        file = _parse_file(d.pop("file"))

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

        key = d.pop("key")

        label = d.pop("label")

        def _parse_monitored(data: object) -> bool | None:
            if data is None:
                return data
            return cast(bool | None, data)

        monitored = _parse_monitored(d.pop("monitored"))

        def _parse_name(data: object) -> None | str:
            if data is None:
                return data
            return cast(None | str, data)

        name = _parse_name(d.pop("name"))

        ordering = cast(list[int], d.pop("ordering"))

        unreleased = d.pop("unreleased")

        def _parse_wanted_reason(data: object) -> None | str:
            if data is None:
                return data
            return cast(None | str, data)

        wanted_reason = _parse_wanted_reason(d.pop("wanted_reason"))

        item_row_response = cls(
            acquisition=acquisition,
            dated=dated,
            file=file,
            group=group,
            key=key,
            label=label,
            monitored=monitored,
            name=name,
            ordering=ordering,
            unreleased=unreleased,
            wanted_reason=wanted_reason,
        )

        item_row_response.additional_properties = d
        return item_row_response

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

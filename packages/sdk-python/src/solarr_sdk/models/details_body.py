from __future__ import annotations

import datetime
from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

T = TypeVar("T", bound="DetailsBody")


@_attrs_define
class DetailsBody:
    """Where a target lives and how the host should treat it.

    Attributes:
        added (datetime.datetime | None | Unset):
        monitored (bool | Unset):  Default: True.
        path (None | str | Unset):
        root_folder (None | str | Unset):
    """

    added: datetime.datetime | None | Unset = UNSET
    monitored: bool | Unset = True
    path: None | str | Unset = UNSET
    root_folder: None | str | Unset = UNSET
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        added: None | str | Unset
        if isinstance(self.added, Unset):
            added = UNSET
        elif isinstance(self.added, datetime.datetime):
            added = self.added.isoformat()
        else:
            added = self.added

        monitored = self.monitored

        path: None | str | Unset
        if isinstance(self.path, Unset):
            path = UNSET
        else:
            path = self.path

        root_folder: None | str | Unset
        if isinstance(self.root_folder, Unset):
            root_folder = UNSET
        else:
            root_folder = self.root_folder

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({})
        if added is not UNSET:
            field_dict["added"] = added
        if monitored is not UNSET:
            field_dict["monitored"] = monitored
        if path is not UNSET:
            field_dict["path"] = path
        if root_folder is not UNSET:
            field_dict["root_folder"] = root_folder

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)

        def _parse_added(data: object) -> datetime.datetime | None | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            try:
                if not isinstance(data, str):
                    raise TypeError()
                added_type_0 = datetime.datetime.fromisoformat(data)

                return added_type_0
            except (TypeError, ValueError, AttributeError, KeyError):
                pass
            return cast(datetime.datetime | None | Unset, data)

        added = _parse_added(d.pop("added", UNSET))

        monitored = d.pop("monitored", UNSET)

        def _parse_path(data: object) -> None | str | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(None | str | Unset, data)

        path = _parse_path(d.pop("path", UNSET))

        def _parse_root_folder(data: object) -> None | str | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(None | str | Unset, data)

        root_folder = _parse_root_folder(d.pop("root_folder", UNSET))

        details_body = cls(
            added=added,
            monitored=monitored,
            path=path,
            root_folder=root_folder,
        )

        details_body.additional_properties = d
        return details_body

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

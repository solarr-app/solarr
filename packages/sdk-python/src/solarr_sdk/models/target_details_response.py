from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

T = TypeVar("T", bound="TargetDetailsResponse")


@_attrs_define
class TargetDetailsResponse:
    """Where a target lives and how the host treats it.

    The whole document is nullable on its parent: "the host was never told"
    and "the host was told nothing" are different facts, and a filled-in blank
    would make the difference unrecoverable for every reader downstream.

        Attributes:
            added (None | str):
            monitored (bool):
            path (None | str):
            root_folder (None | str):
    """

    added: None | str
    monitored: bool
    path: None | str
    root_folder: None | str
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        added: None | str
        added = self.added

        monitored = self.monitored

        path: None | str
        path = self.path

        root_folder: None | str
        root_folder = self.root_folder

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "added": added,
                "monitored": monitored,
                "path": path,
                "root_folder": root_folder,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)

        def _parse_added(data: object) -> None | str:
            if data is None:
                return data
            return cast(None | str, data)

        added = _parse_added(d.pop("added"))

        monitored = d.pop("monitored")

        def _parse_path(data: object) -> None | str:
            if data is None:
                return data
            return cast(None | str, data)

        path = _parse_path(d.pop("path"))

        def _parse_root_folder(data: object) -> None | str:
            if data is None:
                return data
            return cast(None | str, data)

        root_folder = _parse_root_folder(d.pop("root_folder"))

        target_details_response = cls(
            added=added,
            monitored=monitored,
            path=path,
            root_folder=root_folder,
        )

        target_details_response.additional_properties = d
        return target_details_response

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

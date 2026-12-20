from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

T = TypeVar("T", bound="AddChoicesModel")


@_attrs_define
class AddChoicesModel:
    """What the last title of one media kind was added with.

    Attributes:
        minimum_availability (None | str | Unset):
        monitor (None | str | Unset):
        profile (None | str | Unset):
        root_folder (None | str | Unset):
        search (bool | None | Unset):
    """

    minimum_availability: None | str | Unset = UNSET
    monitor: None | str | Unset = UNSET
    profile: None | str | Unset = UNSET
    root_folder: None | str | Unset = UNSET
    search: bool | None | Unset = UNSET

    def to_dict(self) -> dict[str, Any]:
        minimum_availability: None | str | Unset
        if isinstance(self.minimum_availability, Unset):
            minimum_availability = UNSET
        else:
            minimum_availability = self.minimum_availability

        monitor: None | str | Unset
        if isinstance(self.monitor, Unset):
            monitor = UNSET
        else:
            monitor = self.monitor

        profile: None | str | Unset
        if isinstance(self.profile, Unset):
            profile = UNSET
        else:
            profile = self.profile

        root_folder: None | str | Unset
        if isinstance(self.root_folder, Unset):
            root_folder = UNSET
        else:
            root_folder = self.root_folder

        search: bool | None | Unset
        if isinstance(self.search, Unset):
            search = UNSET
        else:
            search = self.search

        field_dict: dict[str, Any] = {}

        field_dict.update({})
        if minimum_availability is not UNSET:
            field_dict["minimum_availability"] = minimum_availability
        if monitor is not UNSET:
            field_dict["monitor"] = monitor
        if profile is not UNSET:
            field_dict["profile"] = profile
        if root_folder is not UNSET:
            field_dict["root_folder"] = root_folder
        if search is not UNSET:
            field_dict["search"] = search

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)

        def _parse_minimum_availability(data: object) -> None | str | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(None | str | Unset, data)

        minimum_availability = _parse_minimum_availability(
            d.pop("minimum_availability", UNSET)
        )

        def _parse_monitor(data: object) -> None | str | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(None | str | Unset, data)

        monitor = _parse_monitor(d.pop("monitor", UNSET))

        def _parse_profile(data: object) -> None | str | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(None | str | Unset, data)

        profile = _parse_profile(d.pop("profile", UNSET))

        def _parse_root_folder(data: object) -> None | str | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(None | str | Unset, data)

        root_folder = _parse_root_folder(d.pop("root_folder", UNSET))

        def _parse_search(data: object) -> bool | None | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(bool | None | Unset, data)

        search = _parse_search(d.pop("search", UNSET))

        add_choices_model = cls(
            minimum_availability=minimum_availability,
            monitor=monitor,
            profile=profile,
            root_folder=root_folder,
            search=search,
        )

        return add_choices_model

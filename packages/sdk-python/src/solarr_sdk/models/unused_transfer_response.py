from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

T = TypeVar("T", bound="UnusedTransferResponse")


@_attrs_define
class UnusedTransferResponse:
    """One finished download no library file uses (ADR-0071).

    ``name``, ``size`` and ``ratio`` are what the client reported, null when it
    did not. ``acquisition`` is the newest queue entry bound to it, if any.

        Attributes:
            acquisition (None | str):
            client (str):
            client_name (str):
            handle (str):
            name (None | str):
            ratio (float | None):
            seed_goal_met (bool | None):
            size (int | None):
    """

    acquisition: None | str
    client: str
    client_name: str
    handle: str
    name: None | str
    ratio: float | None
    seed_goal_met: bool | None
    size: int | None
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        acquisition: None | str
        acquisition = self.acquisition

        client = self.client

        client_name = self.client_name

        handle = self.handle

        name: None | str
        name = self.name

        ratio: float | None
        ratio = self.ratio

        seed_goal_met: bool | None
        seed_goal_met = self.seed_goal_met

        size: int | None
        size = self.size

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "acquisition": acquisition,
                "client": client,
                "client_name": client_name,
                "handle": handle,
                "name": name,
                "ratio": ratio,
                "seed_goal_met": seed_goal_met,
                "size": size,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)

        def _parse_acquisition(data: object) -> None | str:
            if data is None:
                return data
            return cast(None | str, data)

        acquisition = _parse_acquisition(d.pop("acquisition"))

        client = d.pop("client")

        client_name = d.pop("client_name")

        handle = d.pop("handle")

        def _parse_name(data: object) -> None | str:
            if data is None:
                return data
            return cast(None | str, data)

        name = _parse_name(d.pop("name"))

        def _parse_ratio(data: object) -> float | None:
            if data is None:
                return data
            return cast(float | None, data)

        ratio = _parse_ratio(d.pop("ratio"))

        def _parse_seed_goal_met(data: object) -> bool | None:
            if data is None:
                return data
            return cast(bool | None, data)

        seed_goal_met = _parse_seed_goal_met(d.pop("seed_goal_met"))

        def _parse_size(data: object) -> int | None:
            if data is None:
                return data
            return cast(int | None, data)

        size = _parse_size(d.pop("size"))

        unused_transfer_response = cls(
            acquisition=acquisition,
            client=client,
            client_name=client_name,
            handle=handle,
            name=name,
            ratio=ratio,
            seed_goal_met=seed_goal_met,
            size=size,
        )

        unused_transfer_response.additional_properties = d
        return unused_transfer_response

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

from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

T = TypeVar("T", bound="AcquisitionTransitionResponse")


@_attrs_define
class AcquisitionTransitionResponse:
    """One recorded step of an acquisition.

    ``recorded`` is null for a step written before the host kept the time.

        Attributes:
            acquisition (str):
            message (str):
            position (int):
            recorded (None | str):
            state (str):
    """

    acquisition: str
    message: str
    position: int
    recorded: None | str
    state: str
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        acquisition = self.acquisition

        message = self.message

        position = self.position

        recorded: None | str
        recorded = self.recorded

        state = self.state

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "acquisition": acquisition,
                "message": message,
                "position": position,
                "recorded": recorded,
                "state": state,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        acquisition = d.pop("acquisition")

        message = d.pop("message")

        position = d.pop("position")

        def _parse_recorded(data: object) -> None | str:
            if data is None:
                return data
            return cast(None | str, data)

        recorded = _parse_recorded(d.pop("recorded"))

        state = d.pop("state")

        acquisition_transition_response = cls(
            acquisition=acquisition,
            message=message,
            position=position,
            recorded=recorded,
            state=state,
        )

        acquisition_transition_response.additional_properties = d
        return acquisition_transition_response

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

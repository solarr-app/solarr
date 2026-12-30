from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

if TYPE_CHECKING:
    from ..models.request_holding_response import RequestHoldingResponse


T = TypeVar("T", bound="RequestablePartResponse")


@_attrs_define
class RequestablePartResponse:
    """
    Attributes:
        holding (None | RequestHoldingResponse):
        key (str):
        kind (str):
        label (str):
        number (int | None):
    """

    holding: None | RequestHoldingResponse
    key: str
    kind: str
    label: str
    number: int | None
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        from ..models.request_holding_response import RequestHoldingResponse  # noqa: PLC0415

        holding: dict[str, Any] | None
        if isinstance(self.holding, RequestHoldingResponse):
            holding = self.holding.to_dict()
        else:
            holding = self.holding

        key = self.key

        kind = self.kind

        label = self.label

        number: int | None
        number = self.number

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "holding": holding,
                "key": key,
                "kind": kind,
                "label": label,
                "number": number,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.request_holding_response import RequestHoldingResponse  # noqa: PLC0415

        d = dict(src_dict)

        def _parse_holding(data: object) -> None | RequestHoldingResponse:
            if data is None:
                return data
            try:
                if not isinstance(data, dict):
                    raise TypeError()
                holding_type_0 = RequestHoldingResponse.from_dict(data)

                return holding_type_0
            except (TypeError, ValueError, AttributeError, KeyError):
                pass
            return cast(None | RequestHoldingResponse, data)

        holding = _parse_holding(d.pop("holding"))

        key = d.pop("key")

        kind = d.pop("kind")

        label = d.pop("label")

        def _parse_number(data: object) -> int | None:
            if data is None:
                return data
            return cast(int | None, data)

        number = _parse_number(d.pop("number"))

        requestable_part_response = cls(
            holding=holding,
            key=key,
            kind=kind,
            label=label,
            number=number,
        )

        requestable_part_response.additional_properties = d
        return requestable_part_response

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

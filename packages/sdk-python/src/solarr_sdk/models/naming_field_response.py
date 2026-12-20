from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..models.naming_field_response_role import (
    NamingFieldResponseRole,
    check_naming_field_response_role,
)
from ..types import UNSET, Unset

if TYPE_CHECKING:
    from ..models.naming_token_response import NamingTokenResponse


T = TypeVar("T", bound="NamingFieldResponse")


@_attrs_define
class NamingFieldResponse:
    """One naming setting a media module declares, with its saved value.

    Attributes:
        choices (list[str]):
        default (str):
        key (str):
        role (NamingFieldResponseRole):
        tokens (list[NamingTokenResponse]):
        value (str):
    """

    choices: list[str]
    default: str
    key: str
    role: NamingFieldResponseRole
    tokens: list[NamingTokenResponse]
    value: str
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        from ..models.naming_token_response import NamingTokenResponse  # noqa: PLC0415

        choices = self.choices

        default = self.default

        key = self.key

        role: str = self.role

        tokens = []
        for tokens_item_data in self.tokens:
            tokens_item = tokens_item_data.to_dict()
            tokens.append(tokens_item)

        value = self.value

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "choices": choices,
                "default": default,
                "key": key,
                "role": role,
                "tokens": tokens,
                "value": value,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.naming_token_response import NamingTokenResponse  # noqa: PLC0415

        d = dict(src_dict)
        choices = cast(list[str], d.pop("choices"))

        default = d.pop("default")

        key = d.pop("key")

        role = check_naming_field_response_role(d.pop("role"))

        tokens = []
        _tokens = d.pop("tokens")
        for tokens_item_data in _tokens:
            tokens_item = NamingTokenResponse.from_dict(tokens_item_data)

            tokens.append(tokens_item)

        value = d.pop("value")

        naming_field_response = cls(
            choices=choices,
            default=default,
            key=key,
            role=role,
            tokens=tokens,
            value=value,
        )

        naming_field_response.additional_properties = d
        return naming_field_response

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

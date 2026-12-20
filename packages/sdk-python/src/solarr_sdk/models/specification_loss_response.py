from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

T = TypeVar("T", bound="SpecificationLossResponse")


@_attrs_define
class SpecificationLossResponse:
    """One condition a translation could not carry, named and classified.

    ``reason`` is a stable token, never a sentence, and it is four values wide:
    ``unknown-implementation`` where upstream names a condition this host has
    no counterpart for at all, ``unmappable-value`` where it has one and the
    value is outside what this host can map, ``invalid-value`` where the value
    mapped and the native model refused what it produced, and
    ``unnumbered-value`` on the way back out, where a stored condition names
    something the chosen application has no id for.

    A token rather than prose because the reader's language is the client's
    business. A host that composed the sentence would be dictating English into
    every interface that ever displays this, and the four cases lead to
    different advice — a guide naming an implementation this host has never
    heard of is nothing the reader can fix, while a value outside a table might
    be.

        Attributes:
            implementation (str):
            reason (str):
    """

    implementation: str
    reason: str
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        implementation = self.implementation

        reason = self.reason

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "implementation": implementation,
                "reason": reason,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        implementation = d.pop("implementation")

        reason = d.pop("reason")

        specification_loss_response = cls(
            implementation=implementation,
            reason=reason,
        )

        specification_loss_response.additional_properties = d
        return specification_loss_response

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

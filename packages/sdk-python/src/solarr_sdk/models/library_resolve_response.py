from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..models.library_resolve_response_unavailable_reason_type_0 import (
    LibraryResolveResponseUnavailableReasonType0,
    check_library_resolve_response_unavailable_reason_type_0,
)
from ..types import UNSET, Unset

if TYPE_CHECKING:
    from ..models.metadata_identifier_response import MetadataIdentifierResponse


T = TypeVar("T", bound="LibraryResolveResponse")


@_attrs_define
class LibraryResolveResponse:
    """Operator identity resolution for one external identifier.

    Attributes:
        addable (bool):
        native (MetadataIdentifierResponse | None):
        refused_parts (list[str]):
        target (None | str):
        unavailable_reason (LibraryResolveResponseUnavailableReasonType0 | None):
    """

    addable: bool
    native: MetadataIdentifierResponse | None
    refused_parts: list[str]
    target: None | str
    unavailable_reason: LibraryResolveResponseUnavailableReasonType0 | None
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        from ..models.metadata_identifier_response import MetadataIdentifierResponse  # noqa: PLC0415

        addable = self.addable

        native: dict[str, Any] | None
        if isinstance(self.native, MetadataIdentifierResponse):
            native = self.native.to_dict()
        else:
            native = self.native

        refused_parts = self.refused_parts

        target: None | str
        target = self.target

        unavailable_reason: None | str
        if isinstance(self.unavailable_reason, str):
            unavailable_reason = self.unavailable_reason
        else:
            unavailable_reason = self.unavailable_reason

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "addable": addable,
                "native": native,
                "refused_parts": refused_parts,
                "target": target,
                "unavailable_reason": unavailable_reason,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.metadata_identifier_response import MetadataIdentifierResponse  # noqa: PLC0415

        d = dict(src_dict)
        addable = d.pop("addable")

        def _parse_native(data: object) -> MetadataIdentifierResponse | None:
            if data is None:
                return data
            try:
                if not isinstance(data, dict):
                    raise TypeError()
                native_type_0 = MetadataIdentifierResponse.from_dict(data)

                return native_type_0
            except (TypeError, ValueError, AttributeError, KeyError):
                pass
            return cast(MetadataIdentifierResponse | None, data)

        native = _parse_native(d.pop("native"))

        refused_parts = cast(list[str], d.pop("refused_parts"))

        def _parse_target(data: object) -> None | str:
            if data is None:
                return data
            return cast(None | str, data)

        target = _parse_target(d.pop("target"))

        def _parse_unavailable_reason(
            data: object,
        ) -> LibraryResolveResponseUnavailableReasonType0 | None:
            if data is None:
                return data
            try:
                if not isinstance(data, str):
                    raise TypeError()
                unavailable_reason_type_0 = (
                    check_library_resolve_response_unavailable_reason_type_0(data)
                )

                return unavailable_reason_type_0
            except (TypeError, ValueError, AttributeError, KeyError):
                pass
            return cast(LibraryResolveResponseUnavailableReasonType0 | None, data)

        unavailable_reason = _parse_unavailable_reason(d.pop("unavailable_reason"))

        library_resolve_response = cls(
            addable=addable,
            native=native,
            refused_parts=refused_parts,
            target=target,
            unavailable_reason=unavailable_reason,
        )

        library_resolve_response.additional_properties = d
        return library_resolve_response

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

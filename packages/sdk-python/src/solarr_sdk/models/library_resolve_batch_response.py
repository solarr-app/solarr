from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

if TYPE_CHECKING:
    from ..models.library_resolve_batch_match_response import (
        LibraryResolveBatchMatchResponse,
    )


T = TypeVar("T", bound="LibraryResolveBatchResponse")


@_attrs_define
class LibraryResolveBatchResponse:
    """Matches found locally with zero outbound provider calls.

    Attributes:
        matches (list[LibraryResolveBatchMatchResponse]):
    """

    matches: list[LibraryResolveBatchMatchResponse]
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        from ..models.library_resolve_batch_match_response import (
            LibraryResolveBatchMatchResponse,  # noqa: PLC0415
        )

        matches = []
        for matches_item_data in self.matches:
            matches_item = matches_item_data.to_dict()
            matches.append(matches_item)

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "matches": matches,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.library_resolve_batch_match_response import (
            LibraryResolveBatchMatchResponse,  # noqa: PLC0415
        )

        d = dict(src_dict)
        matches = []
        _matches = d.pop("matches")
        for matches_item_data in _matches:
            matches_item = LibraryResolveBatchMatchResponse.from_dict(matches_item_data)

            matches.append(matches_item)

        library_resolve_batch_response = cls(
            matches=matches,
        )

        library_resolve_batch_response.additional_properties = d
        return library_resolve_batch_response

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

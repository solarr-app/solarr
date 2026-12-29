from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

T = TypeVar("T", bound="ChangeEventResponse")


@_attrs_define
class ChangeEventResponse:
    """One notice from the change feed: a scope of a reader's cache is stale.

    Deliberately not the changed row. A feed carrying payloads would be a
    second source of truth for a document the client pages, filters and sorts
    through a read model it does not own, and the two would disagree the first
    time either side changed. The client is told what to re-ask, and asks it.

    ``scope`` is the client's own cache vocabulary — ``queue``, ``history``,
    ``overview``, ``library``, ``calendar``, ``target``, ``activity``,
    ``media-kinds`` — so the browser
    invalidates what it was told rather than translating a host table name.

    ``owner`` and ``key`` are the opaque halves of the target a target-scoped
    notice happened to, and are null together on every other scope.

        Attributes:
            key (None | str):
            owner (None | str):
            scope (str):
            seq (int):
    """

    key: None | str
    owner: None | str
    scope: str
    seq: int
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        key: None | str
        key = self.key

        owner: None | str
        owner = self.owner

        scope = self.scope

        seq = self.seq

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "key": key,
                "owner": owner,
                "scope": scope,
                "seq": seq,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)

        def _parse_key(data: object) -> None | str:
            if data is None:
                return data
            return cast(None | str, data)

        key = _parse_key(d.pop("key"))

        def _parse_owner(data: object) -> None | str:
            if data is None:
                return data
            return cast(None | str, data)

        owner = _parse_owner(d.pop("owner"))

        scope = d.pop("scope")

        seq = d.pop("seq")

        change_event_response = cls(
            key=key,
            owner=owner,
            scope=scope,
            seq=seq,
        )

        change_event_response.additional_properties = d
        return change_event_response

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

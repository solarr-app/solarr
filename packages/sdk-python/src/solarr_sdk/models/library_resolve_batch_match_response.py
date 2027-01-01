from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..models.library_resolve_batch_match_response_status import (
    LibraryResolveBatchMatchResponseStatus,
    check_library_resolve_batch_match_response_status,
)
from ..types import UNSET, Unset

T = TypeVar("T", bound="LibraryResolveBatchMatchResponse")


@_attrs_define
class LibraryResolveBatchMatchResponse:
    """One unambiguous local library match and its operator status.

    Attributes:
        files (int):
        items (int):
        kind (str):
        namespace (str):
        so_far (bool):
        status (LibraryResolveBatchMatchResponseStatus):
        target (str):
        value (str):
    """

    files: int
    items: int
    kind: str
    namespace: str
    so_far: bool
    status: LibraryResolveBatchMatchResponseStatus
    target: str
    value: str
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        files = self.files

        items = self.items

        kind = self.kind

        namespace = self.namespace

        so_far = self.so_far

        status: str = self.status

        target = self.target

        value = self.value

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "files": files,
                "items": items,
                "kind": kind,
                "namespace": namespace,
                "so_far": so_far,
                "status": status,
                "target": target,
                "value": value,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        files = d.pop("files")

        items = d.pop("items")

        kind = d.pop("kind")

        namespace = d.pop("namespace")

        so_far = d.pop("so_far")

        status = check_library_resolve_batch_match_response_status(d.pop("status"))

        target = d.pop("target")

        value = d.pop("value")

        library_resolve_batch_match_response = cls(
            files=files,
            items=items,
            kind=kind,
            namespace=namespace,
            so_far=so_far,
            status=status,
            target=target,
            value=value,
        )

        library_resolve_batch_match_response.additional_properties = d
        return library_resolve_batch_match_response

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

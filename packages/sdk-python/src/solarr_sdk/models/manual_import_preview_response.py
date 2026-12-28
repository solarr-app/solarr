from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..models.manual_import_preview_response_status import (
    ManualImportPreviewResponseStatus,
    check_manual_import_preview_response_status,
)
from ..types import UNSET, Unset

T = TypeVar("T", bound="ManualImportPreviewResponse")


@_attrs_define
class ManualImportPreviewResponse:
    """What importing one unit as the stated items would do; nothing is written.

    ``ready`` imports, ``already_imported`` is a no-op the host recognized, and
    ``blocked`` carries the reason the import would be refused. ``warning`` is
    non-empty when a download for these items is still in progress: it imports
    over this file later only if it is an upgrade of it.

        Attributes:
            destination (None | str):
            destinations (list[str]):
            item_keys (list[str]):
            path (str):
            quality (None | str):
            reason (str):
            status (ManualImportPreviewResponseStatus):
            target (None | str):
            warning (str | Unset):  Default: ''.
    """

    destination: None | str
    destinations: list[str]
    item_keys: list[str]
    path: str
    quality: None | str
    reason: str
    status: ManualImportPreviewResponseStatus
    target: None | str
    warning: str | Unset = ""
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        destination: None | str
        destination = self.destination

        destinations = self.destinations

        item_keys = self.item_keys

        path = self.path

        quality: None | str
        quality = self.quality

        reason = self.reason

        status: str = self.status

        target: None | str
        target = self.target

        warning = self.warning

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "destination": destination,
                "destinations": destinations,
                "item_keys": item_keys,
                "path": path,
                "quality": quality,
                "reason": reason,
                "status": status,
                "target": target,
            }
        )
        if warning is not UNSET:
            field_dict["warning"] = warning

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)

        def _parse_destination(data: object) -> None | str:
            if data is None:
                return data
            return cast(None | str, data)

        destination = _parse_destination(d.pop("destination"))

        destinations = cast(list[str], d.pop("destinations"))

        item_keys = cast(list[str], d.pop("item_keys"))

        path = d.pop("path")

        def _parse_quality(data: object) -> None | str:
            if data is None:
                return data
            return cast(None | str, data)

        quality = _parse_quality(d.pop("quality"))

        reason = d.pop("reason")

        status = check_manual_import_preview_response_status(d.pop("status"))

        def _parse_target(data: object) -> None | str:
            if data is None:
                return data
            return cast(None | str, data)

        target = _parse_target(d.pop("target"))

        warning = d.pop("warning", UNSET)

        manual_import_preview_response = cls(
            destination=destination,
            destinations=destinations,
            item_keys=item_keys,
            path=path,
            quality=quality,
            reason=reason,
            status=status,
            target=target,
            warning=warning,
        )

        manual_import_preview_response.additional_properties = d
        return manual_import_preview_response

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

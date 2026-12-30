from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

T = TypeVar("T", bound="BulkEditBody")


@_attrs_define
class BulkEditBody:
    """One editorial decision for many targets.

    Every edit is optional and defaults to saying nothing, the same rule
    :class:`MonitoringBody` follows. ``profile`` distinguishes its two absences:
    omitting the field leaves every assignment alone, while sending it as null
    clears the assignments so those targets inherit the default profile again.

        Attributes:
            targets (list[str]):
            monitored (bool | None | Unset):
            numbering (None | str | Unset):
            profile (None | str | Unset):
    """

    targets: list[str]
    monitored: bool | None | Unset = UNSET
    numbering: None | str | Unset = UNSET
    profile: None | str | Unset = UNSET
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        targets = self.targets

        monitored: bool | None | Unset
        if isinstance(self.monitored, Unset):
            monitored = UNSET
        else:
            monitored = self.monitored

        numbering: None | str | Unset
        if isinstance(self.numbering, Unset):
            numbering = UNSET
        else:
            numbering = self.numbering

        profile: None | str | Unset
        if isinstance(self.profile, Unset):
            profile = UNSET
        else:
            profile = self.profile

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "targets": targets,
            }
        )
        if monitored is not UNSET:
            field_dict["monitored"] = monitored
        if numbering is not UNSET:
            field_dict["numbering"] = numbering
        if profile is not UNSET:
            field_dict["profile"] = profile

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        targets = cast(list[str], d.pop("targets"))

        def _parse_monitored(data: object) -> bool | None | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(bool | None | Unset, data)

        monitored = _parse_monitored(d.pop("monitored", UNSET))

        def _parse_numbering(data: object) -> None | str | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(None | str | Unset, data)

        numbering = _parse_numbering(d.pop("numbering", UNSET))

        def _parse_profile(data: object) -> None | str | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(None | str | Unset, data)

        profile = _parse_profile(d.pop("profile", UNSET))

        bulk_edit_body = cls(
            targets=targets,
            monitored=monitored,
            numbering=numbering,
            profile=profile,
        )

        bulk_edit_body.additional_properties = d
        return bulk_edit_body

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

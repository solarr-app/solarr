from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

T = TypeVar("T", bound="ProfileAssignmentBody")


@_attrs_define
class ProfileAssignmentBody:
    """The profile one target selects releases with, or no profile at all.

    ``profile`` is nullable for the same reason it is on
    :class:`BulkEditBody`, and clearing it means the same thing here: a null
    drops the target's own assignment so it inherits the default profile
    again, which is a real editorial decision and not a way of saying nothing.
    A deployment that redefines the default is the whole point of inheriting
    it, so returning a target to the default has to be sayable.

    The field is required, though, where the bulk body's is optional. A bulk
    edit carries two independent edits and has to distinguish leaving the
    assignment alone from clearing it; this body edits one thing, so a request
    that omits it is not an edit at all and is refused rather than answered
    with a no-op that reads like success.

        Attributes:
            profile (None | str):
            target (str):
    """

    profile: None | str
    target: str
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        profile: None | str
        profile = self.profile

        target = self.target

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "profile": profile,
                "target": target,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)

        def _parse_profile(data: object) -> None | str:
            if data is None:
                return data
            return cast(None | str, data)

        profile = _parse_profile(d.pop("profile"))

        target = d.pop("target")

        profile_assignment_body = cls(
            profile=profile,
            target=target,
        )

        profile_assignment_body.additional_properties = d
        return profile_assignment_body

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

from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

if TYPE_CHECKING:
    from ..models.wanted_row_response import WantedRowResponse


T = TypeVar("T", bound="WantedTitleResponse")


@_attrs_define
class WantedTitleResponse:
    """One title with everything it still wants counted.

    Attributes:
        cutoff_unmet (int):
        key (str):
        kind (str):
        missing (int):
        only (None | WantedRowResponse):
        owner (str):
        profile (str):
        profile_name (str):
        target (str):
        title (str):
    """

    cutoff_unmet: int
    key: str
    kind: str
    missing: int
    only: None | WantedRowResponse
    owner: str
    profile: str
    profile_name: str
    target: str
    title: str
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        from ..models.wanted_row_response import WantedRowResponse  # noqa: PLC0415

        cutoff_unmet = self.cutoff_unmet

        key = self.key

        kind = self.kind

        missing = self.missing

        only: dict[str, Any] | None
        if isinstance(self.only, WantedRowResponse):
            only = self.only.to_dict()
        else:
            only = self.only

        owner = self.owner

        profile = self.profile

        profile_name = self.profile_name

        target = self.target

        title = self.title

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "cutoff_unmet": cutoff_unmet,
                "key": key,
                "kind": kind,
                "missing": missing,
                "only": only,
                "owner": owner,
                "profile": profile,
                "profile_name": profile_name,
                "target": target,
                "title": title,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.wanted_row_response import WantedRowResponse  # noqa: PLC0415

        d = dict(src_dict)
        cutoff_unmet = d.pop("cutoff_unmet")

        key = d.pop("key")

        kind = d.pop("kind")

        missing = d.pop("missing")

        def _parse_only(data: object) -> None | WantedRowResponse:
            if data is None:
                return data
            try:
                if not isinstance(data, dict):
                    raise TypeError()
                only_type_0 = WantedRowResponse.from_dict(data)

                return only_type_0
            except (TypeError, ValueError, AttributeError, KeyError):
                pass
            return cast(None | WantedRowResponse, data)

        only = _parse_only(d.pop("only"))

        owner = d.pop("owner")

        profile = d.pop("profile")

        profile_name = d.pop("profile_name")

        target = d.pop("target")

        title = d.pop("title")

        wanted_title_response = cls(
            cutoff_unmet=cutoff_unmet,
            key=key,
            kind=kind,
            missing=missing,
            only=only,
            owner=owner,
            profile=profile,
            profile_name=profile_name,
            target=target,
            title=title,
        )

        wanted_title_response.additional_properties = d
        return wanted_title_response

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

from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

T = TypeVar("T", bound="TitleRequestBody")


@_attrs_define
class TitleRequestBody:
    """One title to ask for, by a source's id; ``parts`` for a divided one.

    Placement and add-time override fields are accepted from operators only
    and refused with 403 for requesters.

        Attributes:
            kind (str):
            namespace (str):
            value (str):
            minimum_availability (None | str | Unset):
            numbering (None | str | Unset):
            parts (list[str] | Unset):
            profile (None | str | Unset):
            root_folder (None | str | Unset):
    """

    kind: str
    namespace: str
    value: str
    minimum_availability: None | str | Unset = UNSET
    numbering: None | str | Unset = UNSET
    parts: list[str] | Unset = UNSET
    profile: None | str | Unset = UNSET
    root_folder: None | str | Unset = UNSET

    def to_dict(self) -> dict[str, Any]:
        kind = self.kind

        namespace = self.namespace

        value = self.value

        minimum_availability: None | str | Unset
        if isinstance(self.minimum_availability, Unset):
            minimum_availability = UNSET
        else:
            minimum_availability = self.minimum_availability

        numbering: None | str | Unset
        if isinstance(self.numbering, Unset):
            numbering = UNSET
        else:
            numbering = self.numbering

        parts: list[str] | Unset = UNSET
        if not isinstance(self.parts, Unset):
            parts = self.parts

        profile: None | str | Unset
        if isinstance(self.profile, Unset):
            profile = UNSET
        else:
            profile = self.profile

        root_folder: None | str | Unset
        if isinstance(self.root_folder, Unset):
            root_folder = UNSET
        else:
            root_folder = self.root_folder

        field_dict: dict[str, Any] = {}

        field_dict.update(
            {
                "kind": kind,
                "namespace": namespace,
                "value": value,
            }
        )
        if minimum_availability is not UNSET:
            field_dict["minimum_availability"] = minimum_availability
        if numbering is not UNSET:
            field_dict["numbering"] = numbering
        if parts is not UNSET:
            field_dict["parts"] = parts
        if profile is not UNSET:
            field_dict["profile"] = profile
        if root_folder is not UNSET:
            field_dict["root_folder"] = root_folder

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        kind = d.pop("kind")

        namespace = d.pop("namespace")

        value = d.pop("value")

        def _parse_minimum_availability(data: object) -> None | str | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(None | str | Unset, data)

        minimum_availability = _parse_minimum_availability(
            d.pop("minimum_availability", UNSET)
        )

        def _parse_numbering(data: object) -> None | str | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(None | str | Unset, data)

        numbering = _parse_numbering(d.pop("numbering", UNSET))

        parts = cast(list[str], d.pop("parts", UNSET))

        def _parse_profile(data: object) -> None | str | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(None | str | Unset, data)

        profile = _parse_profile(d.pop("profile", UNSET))

        def _parse_root_folder(data: object) -> None | str | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(None | str | Unset, data)

        root_folder = _parse_root_folder(d.pop("root_folder", UNSET))

        title_request_body = cls(
            kind=kind,
            namespace=namespace,
            value=value,
            minimum_availability=minimum_availability,
            numbering=numbering,
            parts=parts,
            profile=profile,
            root_folder=root_folder,
        )

        return title_request_body

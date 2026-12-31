from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

T = TypeVar("T", bound="RequestableCastMemberResponse")


@_attrs_define
class RequestableCastMemberResponse:
    """
    Attributes:
        character (str):
        episode_count (int | None):
        has_image (bool):
        name (str):
        namespace (None | str):
        value (None | str):
    """

    character: str
    episode_count: int | None
    has_image: bool
    name: str
    namespace: None | str
    value: None | str
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        character = self.character

        episode_count: int | None
        episode_count = self.episode_count

        has_image = self.has_image

        name = self.name

        namespace: None | str
        namespace = self.namespace

        value: None | str
        value = self.value

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "character": character,
                "episode_count": episode_count,
                "has_image": has_image,
                "name": name,
                "namespace": namespace,
                "value": value,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        character = d.pop("character")

        def _parse_episode_count(data: object) -> int | None:
            if data is None:
                return data
            return cast(int | None, data)

        episode_count = _parse_episode_count(d.pop("episode_count"))

        has_image = d.pop("has_image")

        name = d.pop("name")

        def _parse_namespace(data: object) -> None | str:
            if data is None:
                return data
            return cast(None | str, data)

        namespace = _parse_namespace(d.pop("namespace"))

        def _parse_value(data: object) -> None | str:
            if data is None:
                return data
            return cast(None | str, data)

        value = _parse_value(d.pop("value"))

        requestable_cast_member_response = cls(
            character=character,
            episode_count=episode_count,
            has_image=has_image,
            name=name,
            namespace=namespace,
            value=value,
        )

        requestable_cast_member_response.additional_properties = d
        return requestable_cast_member_response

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

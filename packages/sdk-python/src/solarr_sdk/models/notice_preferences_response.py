from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..models.notice_preferences_response_muted_item import (
    NoticePreferencesResponseMutedItem,
    check_notice_preferences_response_muted_item,
)
from ..types import UNSET, Unset

T = TypeVar("T", bound="NoticePreferencesResponse")


@_attrs_define
class NoticePreferencesResponse:
    """Routine activity notices the reader silenced; failures always show.

    Attributes:
        muted (list[NoticePreferencesResponseMutedItem]):
    """

    muted: list[NoticePreferencesResponseMutedItem]
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        muted = []
        for muted_item_data in self.muted:
            muted_item: str = muted_item_data
            muted.append(muted_item)

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "muted": muted,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        muted = []
        _muted = d.pop("muted")
        for muted_item_data in _muted:
            muted_item = check_notice_preferences_response_muted_item(muted_item_data)

            muted.append(muted_item)

        notice_preferences_response = cls(
            muted=muted,
        )

        notice_preferences_response.additional_properties = d
        return notice_preferences_response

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

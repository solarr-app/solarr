from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..models.notice_preferences_patch_muted_type_0_item import (
    NoticePreferencesPatchMutedType0Item,
    check_notice_preferences_patch_muted_type_0_item,
)
from ..types import UNSET, Unset

T = TypeVar("T", bound="NoticePreferencesPatch")


@_attrs_define
class NoticePreferencesPatch:
    """
    Attributes:
        muted (list[NoticePreferencesPatchMutedType0Item] | None | Unset):
    """

    muted: list[NoticePreferencesPatchMutedType0Item] | None | Unset = UNSET

    def to_dict(self) -> dict[str, Any]:
        muted: list[str] | None | Unset
        if isinstance(self.muted, Unset):
            muted = UNSET
        elif isinstance(self.muted, list):
            muted = []
            for muted_type_0_item_data in self.muted:
                muted_type_0_item: str = muted_type_0_item_data
                muted.append(muted_type_0_item)

        else:
            muted = self.muted

        field_dict: dict[str, Any] = {}

        field_dict.update({})
        if muted is not UNSET:
            field_dict["muted"] = muted

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)

        def _parse_muted(
            data: object,
        ) -> list[NoticePreferencesPatchMutedType0Item] | None | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            try:
                if not isinstance(data, list):
                    raise TypeError()
                muted_type_0 = []
                _muted_type_0 = data
                for muted_type_0_item_data in _muted_type_0:
                    muted_type_0_item = (
                        check_notice_preferences_patch_muted_type_0_item(
                            muted_type_0_item_data
                        )
                    )

                    muted_type_0.append(muted_type_0_item)

                return muted_type_0
            except (TypeError, ValueError, AttributeError, KeyError):
                pass
            return cast(list[NoticePreferencesPatchMutedType0Item] | None | Unset, data)

        muted = _parse_muted(d.pop("muted", UNSET))

        notice_preferences_patch = cls(
            muted=muted,
        )

        return notice_preferences_patch

from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..models.queue_page_view_model_page_size_type_0 import (
    QueuePageViewModelPageSizeType0,
    check_queue_page_view_model_page_size_type_0,
)
from ..types import UNSET, Unset

T = TypeVar("T", bound="QueuePageViewModel")


@_attrs_define
class QueuePageViewModel:
    """
    Attributes:
        page_size (None | QueuePageViewModelPageSizeType0 | Unset):
        state (None | str | Unset):
    """

    page_size: None | QueuePageViewModelPageSizeType0 | Unset = UNSET
    state: None | str | Unset = UNSET

    def to_dict(self) -> dict[str, Any]:
        page_size: int | None | Unset
        if isinstance(self.page_size, Unset):
            page_size = UNSET
        elif isinstance(self.page_size, int):
            page_size = self.page_size
        else:
            page_size = self.page_size

        state: None | str | Unset
        if isinstance(self.state, Unset):
            state = UNSET
        else:
            state = self.state

        field_dict: dict[str, Any] = {}

        field_dict.update({})
        if page_size is not UNSET:
            field_dict["page_size"] = page_size
        if state is not UNSET:
            field_dict["state"] = state

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)

        def _parse_page_size(
            data: object,
        ) -> None | QueuePageViewModelPageSizeType0 | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            try:
                if not isinstance(data, int):
                    raise TypeError()
                page_size_type_0 = check_queue_page_view_model_page_size_type_0(data)

                return page_size_type_0
            except (TypeError, ValueError, AttributeError, KeyError):
                pass
            return cast(None | QueuePageViewModelPageSizeType0 | Unset, data)

        page_size = _parse_page_size(d.pop("page_size", UNSET))

        def _parse_state(data: object) -> None | str | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(None | str | Unset, data)

        state = _parse_state(d.pop("state", UNSET))

        queue_page_view_model = cls(
            page_size=page_size,
            state=state,
        )

        return queue_page_view_model

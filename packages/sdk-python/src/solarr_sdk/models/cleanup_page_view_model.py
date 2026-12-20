from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..models.cleanup_page_view_model_direction_type_0 import (
    CleanupPageViewModelDirectionType0,
    check_cleanup_page_view_model_direction_type_0,
)
from ..models.cleanup_page_view_model_page_size_type_0 import (
    CleanupPageViewModelPageSizeType0,
    check_cleanup_page_view_model_page_size_type_0,
)
from ..models.cleanup_page_view_model_preset_type_0 import (
    CleanupPageViewModelPresetType0,
    check_cleanup_page_view_model_preset_type_0,
)
from ..models.cleanup_page_view_model_sort_type_0 import (
    CleanupPageViewModelSortType0,
    check_cleanup_page_view_model_sort_type_0,
)
from ..models.cleanup_page_view_model_status_type_0 import (
    CleanupPageViewModelStatusType0,
    check_cleanup_page_view_model_status_type_0,
)
from ..types import UNSET, Unset

T = TypeVar("T", bound="CleanupPageViewModel")


@_attrs_define
class CleanupPageViewModel:
    """
    Attributes:
        direction (CleanupPageViewModelDirectionType0 | None | Unset):
        page_size (CleanupPageViewModelPageSizeType0 | None | Unset):
        preset (CleanupPageViewModelPresetType0 | None | Unset):
        sort (CleanupPageViewModelSortType0 | None | Unset):
        status (CleanupPageViewModelStatusType0 | None | Unset):
    """

    direction: CleanupPageViewModelDirectionType0 | None | Unset = UNSET
    page_size: CleanupPageViewModelPageSizeType0 | None | Unset = UNSET
    preset: CleanupPageViewModelPresetType0 | None | Unset = UNSET
    sort: CleanupPageViewModelSortType0 | None | Unset = UNSET
    status: CleanupPageViewModelStatusType0 | None | Unset = UNSET

    def to_dict(self) -> dict[str, Any]:
        direction: None | str | Unset
        if isinstance(self.direction, Unset):
            direction = UNSET
        elif isinstance(self.direction, str):
            direction = self.direction
        else:
            direction = self.direction

        page_size: int | None | Unset
        if isinstance(self.page_size, Unset):
            page_size = UNSET
        elif isinstance(self.page_size, int):
            page_size = self.page_size
        else:
            page_size = self.page_size

        preset: None | str | Unset
        if isinstance(self.preset, Unset):
            preset = UNSET
        elif isinstance(self.preset, str):
            preset = self.preset
        else:
            preset = self.preset

        sort: None | str | Unset
        if isinstance(self.sort, Unset):
            sort = UNSET
        elif isinstance(self.sort, str):
            sort = self.sort
        else:
            sort = self.sort

        status: None | str | Unset
        if isinstance(self.status, Unset):
            status = UNSET
        elif isinstance(self.status, str):
            status = self.status
        else:
            status = self.status

        field_dict: dict[str, Any] = {}

        field_dict.update({})
        if direction is not UNSET:
            field_dict["direction"] = direction
        if page_size is not UNSET:
            field_dict["page_size"] = page_size
        if preset is not UNSET:
            field_dict["preset"] = preset
        if sort is not UNSET:
            field_dict["sort"] = sort
        if status is not UNSET:
            field_dict["status"] = status

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)

        def _parse_direction(
            data: object,
        ) -> CleanupPageViewModelDirectionType0 | None | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            try:
                if not isinstance(data, str):
                    raise TypeError()
                direction_type_0 = check_cleanup_page_view_model_direction_type_0(data)

                return direction_type_0
            except (TypeError, ValueError, AttributeError, KeyError):
                pass
            return cast(CleanupPageViewModelDirectionType0 | None | Unset, data)

        direction = _parse_direction(d.pop("direction", UNSET))

        def _parse_page_size(
            data: object,
        ) -> CleanupPageViewModelPageSizeType0 | None | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            try:
                if not isinstance(data, int):
                    raise TypeError()
                page_size_type_0 = check_cleanup_page_view_model_page_size_type_0(data)

                return page_size_type_0
            except (TypeError, ValueError, AttributeError, KeyError):
                pass
            return cast(CleanupPageViewModelPageSizeType0 | None | Unset, data)

        page_size = _parse_page_size(d.pop("page_size", UNSET))

        def _parse_preset(
            data: object,
        ) -> CleanupPageViewModelPresetType0 | None | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            try:
                if not isinstance(data, str):
                    raise TypeError()
                preset_type_0 = check_cleanup_page_view_model_preset_type_0(data)

                return preset_type_0
            except (TypeError, ValueError, AttributeError, KeyError):
                pass
            return cast(CleanupPageViewModelPresetType0 | None | Unset, data)

        preset = _parse_preset(d.pop("preset", UNSET))

        def _parse_sort(data: object) -> CleanupPageViewModelSortType0 | None | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            try:
                if not isinstance(data, str):
                    raise TypeError()
                sort_type_0 = check_cleanup_page_view_model_sort_type_0(data)

                return sort_type_0
            except (TypeError, ValueError, AttributeError, KeyError):
                pass
            return cast(CleanupPageViewModelSortType0 | None | Unset, data)

        sort = _parse_sort(d.pop("sort", UNSET))

        def _parse_status(
            data: object,
        ) -> CleanupPageViewModelStatusType0 | None | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            try:
                if not isinstance(data, str):
                    raise TypeError()
                status_type_0 = check_cleanup_page_view_model_status_type_0(data)

                return status_type_0
            except (TypeError, ValueError, AttributeError, KeyError):
                pass
            return cast(CleanupPageViewModelStatusType0 | None | Unset, data)

        status = _parse_status(d.pop("status", UNSET))

        cleanup_page_view_model = cls(
            direction=direction,
            page_size=page_size,
            preset=preset,
            sort=sort,
            status=status,
        )

        return cleanup_page_view_model

from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..models.library_preferences_patch_default_layout_type_0 import (
    LibraryPreferencesPatchDefaultLayoutType0,
    check_library_preferences_patch_default_layout_type_0,
)
from ..types import UNSET, Unset

if TYPE_CHECKING:
    from ..models.library_preferences_patch_views_by_kind_type_0 import (
        LibraryPreferencesPatchViewsByKindType0,
    )
    from ..models.library_views_options import LibraryViewsOptions


T = TypeVar("T", bound="LibraryPreferencesPatch")


@_attrs_define
class LibraryPreferencesPatch:
    """
    Attributes:
        default_layout (LibraryPreferencesPatchDefaultLayoutType0 | None | Unset):
        views (LibraryViewsOptions | None | Unset):
        views_by_kind (LibraryPreferencesPatchViewsByKindType0 | None | Unset):
    """

    default_layout: LibraryPreferencesPatchDefaultLayoutType0 | None | Unset = UNSET
    views: LibraryViewsOptions | None | Unset = UNSET
    views_by_kind: LibraryPreferencesPatchViewsByKindType0 | None | Unset = UNSET

    def to_dict(self) -> dict[str, Any]:
        from ..models.library_preferences_patch_views_by_kind_type_0 import (
            LibraryPreferencesPatchViewsByKindType0,  # noqa: PLC0415
        )
        from ..models.library_views_options import LibraryViewsOptions  # noqa: PLC0415

        default_layout: None | str | Unset
        if isinstance(self.default_layout, Unset):
            default_layout = UNSET
        elif isinstance(self.default_layout, str):
            default_layout = self.default_layout
        else:
            default_layout = self.default_layout

        views: dict[str, Any] | None | Unset
        if isinstance(self.views, Unset):
            views = UNSET
        elif isinstance(self.views, LibraryViewsOptions):
            views = self.views.to_dict()
        else:
            views = self.views

        views_by_kind: dict[str, Any] | None | Unset
        if isinstance(self.views_by_kind, Unset):
            views_by_kind = UNSET
        elif isinstance(self.views_by_kind, LibraryPreferencesPatchViewsByKindType0):
            views_by_kind = self.views_by_kind.to_dict()
        else:
            views_by_kind = self.views_by_kind

        field_dict: dict[str, Any] = {}

        field_dict.update({})
        if default_layout is not UNSET:
            field_dict["default_layout"] = default_layout
        if views is not UNSET:
            field_dict["views"] = views
        if views_by_kind is not UNSET:
            field_dict["views_by_kind"] = views_by_kind

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.library_preferences_patch_views_by_kind_type_0 import (
            LibraryPreferencesPatchViewsByKindType0,  # noqa: PLC0415
        )
        from ..models.library_views_options import LibraryViewsOptions  # noqa: PLC0415

        d = dict(src_dict)

        def _parse_default_layout(
            data: object,
        ) -> LibraryPreferencesPatchDefaultLayoutType0 | None | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            try:
                if not isinstance(data, str):
                    raise TypeError()
                default_layout_type_0 = (
                    check_library_preferences_patch_default_layout_type_0(data)
                )

                return default_layout_type_0
            except (TypeError, ValueError, AttributeError, KeyError):
                pass
            return cast(LibraryPreferencesPatchDefaultLayoutType0 | None | Unset, data)

        default_layout = _parse_default_layout(d.pop("default_layout", UNSET))

        def _parse_views(data: object) -> LibraryViewsOptions | None | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            try:
                if not isinstance(data, dict):
                    raise TypeError()
                views_type_0 = LibraryViewsOptions.from_dict(data)

                return views_type_0
            except (TypeError, ValueError, AttributeError, KeyError):
                pass
            return cast(LibraryViewsOptions | None | Unset, data)

        views = _parse_views(d.pop("views", UNSET))

        def _parse_views_by_kind(
            data: object,
        ) -> LibraryPreferencesPatchViewsByKindType0 | None | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            try:
                if not isinstance(data, dict):
                    raise TypeError()
                views_by_kind_type_0 = (
                    LibraryPreferencesPatchViewsByKindType0.from_dict(data)
                )

                return views_by_kind_type_0
            except (TypeError, ValueError, AttributeError, KeyError):
                pass
            return cast(LibraryPreferencesPatchViewsByKindType0 | None | Unset, data)

        views_by_kind = _parse_views_by_kind(d.pop("views_by_kind", UNSET))

        library_preferences_patch = cls(
            default_layout=default_layout,
            views=views,
            views_by_kind=views_by_kind,
        )

        return library_preferences_patch

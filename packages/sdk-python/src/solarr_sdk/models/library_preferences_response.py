from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..models.library_preferences_response_default_layout_type_0 import (
    LibraryPreferencesResponseDefaultLayoutType0,
    check_library_preferences_response_default_layout_type_0,
)
from ..types import UNSET, Unset

if TYPE_CHECKING:
    from ..models.library_preferences_response_views_by_kind import (
        LibraryPreferencesResponseViewsByKind,
    )
    from ..models.library_views_response import LibraryViewsResponse


T = TypeVar("T", bound="LibraryPreferencesResponse")


@_attrs_define
class LibraryPreferencesResponse:
    """
    Attributes:
        default_layout (LibraryPreferencesResponseDefaultLayoutType0 | None):
        views (LibraryViewsResponse): Each Library layout's view options.
        views_by_kind (LibraryPreferencesResponseViewsByKind | Unset):
    """

    default_layout: LibraryPreferencesResponseDefaultLayoutType0 | None
    views: LibraryViewsResponse
    views_by_kind: LibraryPreferencesResponseViewsByKind | Unset = UNSET
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        from ..models.library_preferences_response_views_by_kind import (
            LibraryPreferencesResponseViewsByKind,  # noqa: PLC0415
        )
        from ..models.library_views_response import LibraryViewsResponse  # noqa: PLC0415

        default_layout: None | str
        if isinstance(self.default_layout, str):
            default_layout = self.default_layout
        else:
            default_layout = self.default_layout

        views = self.views.to_dict()

        views_by_kind: dict[str, Any] | Unset = UNSET
        if not isinstance(self.views_by_kind, Unset):
            views_by_kind = self.views_by_kind.to_dict()

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "default_layout": default_layout,
                "views": views,
            }
        )
        if views_by_kind is not UNSET:
            field_dict["views_by_kind"] = views_by_kind

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.library_preferences_response_views_by_kind import (
            LibraryPreferencesResponseViewsByKind,  # noqa: PLC0415
        )
        from ..models.library_views_response import LibraryViewsResponse  # noqa: PLC0415

        d = dict(src_dict)

        def _parse_default_layout(
            data: object,
        ) -> LibraryPreferencesResponseDefaultLayoutType0 | None:
            if data is None:
                return data
            try:
                if not isinstance(data, str):
                    raise TypeError()
                default_layout_type_0 = (
                    check_library_preferences_response_default_layout_type_0(data)
                )

                return default_layout_type_0
            except (TypeError, ValueError, AttributeError, KeyError):
                pass
            return cast(LibraryPreferencesResponseDefaultLayoutType0 | None, data)

        default_layout = _parse_default_layout(d.pop("default_layout"))

        views = LibraryViewsResponse.from_dict(d.pop("views"))

        _views_by_kind = d.pop("views_by_kind", UNSET)
        views_by_kind: LibraryPreferencesResponseViewsByKind | Unset
        if isinstance(_views_by_kind, Unset):
            views_by_kind = UNSET
        else:
            views_by_kind = LibraryPreferencesResponseViewsByKind.from_dict(
                _views_by_kind
            )

        library_preferences_response = cls(
            default_layout=default_layout,
            views=views,
            views_by_kind=views_by_kind,
        )

        library_preferences_response.additional_properties = d
        return library_preferences_response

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

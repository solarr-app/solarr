from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..models.shell_preferences_model_start_page_type_0 import (
    ShellPreferencesModelStartPageType0,
    check_shell_preferences_model_start_page_type_0,
)
from ..types import UNSET, Unset

T = TypeVar("T", bound="ShellPreferencesModel")


@_attrs_define
class ShellPreferencesModel:
    """Choices about the application frame rather than one page.

    Attributes:
        start_page (None | ShellPreferencesModelStartPageType0 | Unset):
    """

    start_page: None | ShellPreferencesModelStartPageType0 | Unset = UNSET

    def to_dict(self) -> dict[str, Any]:
        start_page: None | str | Unset
        if isinstance(self.start_page, Unset):
            start_page = UNSET
        elif isinstance(self.start_page, str):
            start_page = self.start_page
        else:
            start_page = self.start_page

        field_dict: dict[str, Any] = {}

        field_dict.update({})
        if start_page is not UNSET:
            field_dict["start_page"] = start_page

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)

        def _parse_start_page(
            data: object,
        ) -> None | ShellPreferencesModelStartPageType0 | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            try:
                if not isinstance(data, str):
                    raise TypeError()
                start_page_type_0 = check_shell_preferences_model_start_page_type_0(
                    data
                )

                return start_page_type_0
            except (TypeError, ValueError, AttributeError, KeyError):
                pass
            return cast(None | ShellPreferencesModelStartPageType0 | Unset, data)

        start_page = _parse_start_page(d.pop("start_page", UNSET))

        shell_preferences_model = cls(
            start_page=start_page,
        )

        return shell_preferences_model

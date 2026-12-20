from __future__ import annotations

from collections.abc import Mapping
from typing import (
    TYPE_CHECKING,
    Any,
    BinaryIO,
    Generator,
    Literal,
    TextIO,
    TypeVar,
    cast,
)

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

if TYPE_CHECKING:
    from ..models.display_preferences_model import DisplayPreferencesModel
    from ..models.library_preferences_patch import LibraryPreferencesPatch
    from ..models.notice_preferences_patch import NoticePreferencesPatch
    from ..models.page_views_model import PageViewsModel
    from ..models.shell_preferences_model import ShellPreferencesModel


T = TypeVar("T", bound="InterfacePreferencesPatch")


@_attrs_define
class InterfacePreferencesPatch:
    """A JSON merge patch (RFC 7386) of the document (ADR-0062).

    An omitted key keeps its saved value; ``null`` clears it back to the
    default. Unknown keys are refused, and the merged document is validated
    as a whole before anything is saved.

        Attributes:
            display (DisplayPreferencesModel | None | Unset):
            library (LibraryPreferencesPatch | None | Unset):
            notices (None | NoticePreferencesPatch | Unset):
            pages (None | PageViewsModel | Unset):
            shell (None | ShellPreferencesModel | Unset):
            version (Literal[1] | None | Unset):
    """

    display: DisplayPreferencesModel | None | Unset = UNSET
    library: LibraryPreferencesPatch | None | Unset = UNSET
    notices: None | NoticePreferencesPatch | Unset = UNSET
    pages: None | PageViewsModel | Unset = UNSET
    shell: None | ShellPreferencesModel | Unset = UNSET
    version: Literal[1] | None | Unset = UNSET

    def to_dict(self) -> dict[str, Any]:
        from ..models.display_preferences_model import DisplayPreferencesModel  # noqa: PLC0415
        from ..models.library_preferences_patch import LibraryPreferencesPatch  # noqa: PLC0415
        from ..models.notice_preferences_patch import NoticePreferencesPatch  # noqa: PLC0415
        from ..models.page_views_model import PageViewsModel  # noqa: PLC0415
        from ..models.shell_preferences_model import ShellPreferencesModel  # noqa: PLC0415

        display: dict[str, Any] | None | Unset
        if isinstance(self.display, Unset):
            display = UNSET
        elif isinstance(self.display, DisplayPreferencesModel):
            display = self.display.to_dict()
        else:
            display = self.display

        library: dict[str, Any] | None | Unset
        if isinstance(self.library, Unset):
            library = UNSET
        elif isinstance(self.library, LibraryPreferencesPatch):
            library = self.library.to_dict()
        else:
            library = self.library

        notices: dict[str, Any] | None | Unset
        if isinstance(self.notices, Unset):
            notices = UNSET
        elif isinstance(self.notices, NoticePreferencesPatch):
            notices = self.notices.to_dict()
        else:
            notices = self.notices

        pages: dict[str, Any] | None | Unset
        if isinstance(self.pages, Unset):
            pages = UNSET
        elif isinstance(self.pages, PageViewsModel):
            pages = self.pages.to_dict()
        else:
            pages = self.pages

        shell: dict[str, Any] | None | Unset
        if isinstance(self.shell, Unset):
            shell = UNSET
        elif isinstance(self.shell, ShellPreferencesModel):
            shell = self.shell.to_dict()
        else:
            shell = self.shell

        version: Literal[1] | None | Unset
        if isinstance(self.version, Unset):
            version = UNSET
        else:
            version = self.version

        field_dict: dict[str, Any] = {}

        field_dict.update({})
        if display is not UNSET:
            field_dict["display"] = display
        if library is not UNSET:
            field_dict["library"] = library
        if notices is not UNSET:
            field_dict["notices"] = notices
        if pages is not UNSET:
            field_dict["pages"] = pages
        if shell is not UNSET:
            field_dict["shell"] = shell
        if version is not UNSET:
            field_dict["version"] = version

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.display_preferences_model import DisplayPreferencesModel  # noqa: PLC0415
        from ..models.library_preferences_patch import LibraryPreferencesPatch  # noqa: PLC0415
        from ..models.notice_preferences_patch import NoticePreferencesPatch  # noqa: PLC0415
        from ..models.page_views_model import PageViewsModel  # noqa: PLC0415
        from ..models.shell_preferences_model import ShellPreferencesModel  # noqa: PLC0415

        d = dict(src_dict)

        def _parse_display(data: object) -> DisplayPreferencesModel | None | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            try:
                if not isinstance(data, dict):
                    raise TypeError()
                display_type_0 = DisplayPreferencesModel.from_dict(data)

                return display_type_0
            except (TypeError, ValueError, AttributeError, KeyError):
                pass
            return cast(DisplayPreferencesModel | None | Unset, data)

        display = _parse_display(d.pop("display", UNSET))

        def _parse_library(data: object) -> LibraryPreferencesPatch | None | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            try:
                if not isinstance(data, dict):
                    raise TypeError()
                library_type_0 = LibraryPreferencesPatch.from_dict(data)

                return library_type_0
            except (TypeError, ValueError, AttributeError, KeyError):
                pass
            return cast(LibraryPreferencesPatch | None | Unset, data)

        library = _parse_library(d.pop("library", UNSET))

        def _parse_notices(data: object) -> None | NoticePreferencesPatch | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            try:
                if not isinstance(data, dict):
                    raise TypeError()
                notices_type_0 = NoticePreferencesPatch.from_dict(data)

                return notices_type_0
            except (TypeError, ValueError, AttributeError, KeyError):
                pass
            return cast(None | NoticePreferencesPatch | Unset, data)

        notices = _parse_notices(d.pop("notices", UNSET))

        def _parse_pages(data: object) -> None | PageViewsModel | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            try:
                if not isinstance(data, dict):
                    raise TypeError()
                pages_type_0 = PageViewsModel.from_dict(data)

                return pages_type_0
            except (TypeError, ValueError, AttributeError, KeyError):
                pass
            return cast(None | PageViewsModel | Unset, data)

        pages = _parse_pages(d.pop("pages", UNSET))

        def _parse_shell(data: object) -> None | ShellPreferencesModel | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            try:
                if not isinstance(data, dict):
                    raise TypeError()
                shell_type_0 = ShellPreferencesModel.from_dict(data)

                return shell_type_0
            except (TypeError, ValueError, AttributeError, KeyError):
                pass
            return cast(None | ShellPreferencesModel | Unset, data)

        shell = _parse_shell(d.pop("shell", UNSET))

        def _parse_version(data: object) -> Literal[1] | None | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            version_type_0 = cast(Literal[1], data)
            if version_type_0 != 1:
                raise ValueError(
                    f"version_type_0 must match const 1, got '{version_type_0}'"
                )
            return version_type_0
            return cast(Literal[1] | None | Unset, data)

        version = _parse_version(d.pop("version", UNSET))

        interface_preferences_patch = cls(
            display=display,
            library=library,
            notices=notices,
            pages=pages,
            shell=shell,
            version=version,
        )

        return interface_preferences_patch

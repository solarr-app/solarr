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
    from ..models.library_preferences_response import LibraryPreferencesResponse
    from ..models.notice_preferences_response import NoticePreferencesResponse
    from ..models.page_views_model import PageViewsModel
    from ..models.shell_preferences_model import ShellPreferencesModel


T = TypeVar("T", bound="InterfacePreferencesResponse")


@_attrs_define
class InterfacePreferencesResponse:
    """The signed-in account's interface preferences document (ADR-0062).

    A null value is "not chosen": the client uses its built-in default.

        Attributes:
            display (DisplayPreferencesModel): How dates and weeks are drawn everywhere.
            library (LibraryPreferencesResponse):
            notices (NoticePreferencesResponse): Routine activity notices the reader silenced; failures always show.
            pages (PageViewsModel): What each page reopens with (ADR-0068).
            shell (ShellPreferencesModel): Choices about the application frame rather than one page.
            version (Literal[1]):
    """

    display: DisplayPreferencesModel
    library: LibraryPreferencesResponse
    notices: NoticePreferencesResponse
    pages: PageViewsModel
    shell: ShellPreferencesModel
    version: Literal[1]
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        from ..models.display_preferences_model import DisplayPreferencesModel  # noqa: PLC0415
        from ..models.library_preferences_response import LibraryPreferencesResponse  # noqa: PLC0415
        from ..models.notice_preferences_response import NoticePreferencesResponse  # noqa: PLC0415
        from ..models.page_views_model import PageViewsModel  # noqa: PLC0415
        from ..models.shell_preferences_model import ShellPreferencesModel  # noqa: PLC0415

        display = self.display.to_dict()

        library = self.library.to_dict()

        notices = self.notices.to_dict()

        pages = self.pages.to_dict()

        shell = self.shell.to_dict()

        version = self.version

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "display": display,
                "library": library,
                "notices": notices,
                "pages": pages,
                "shell": shell,
                "version": version,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.display_preferences_model import DisplayPreferencesModel  # noqa: PLC0415
        from ..models.library_preferences_response import LibraryPreferencesResponse  # noqa: PLC0415
        from ..models.notice_preferences_response import NoticePreferencesResponse  # noqa: PLC0415
        from ..models.page_views_model import PageViewsModel  # noqa: PLC0415
        from ..models.shell_preferences_model import ShellPreferencesModel  # noqa: PLC0415

        d = dict(src_dict)
        display = DisplayPreferencesModel.from_dict(d.pop("display"))

        library = LibraryPreferencesResponse.from_dict(d.pop("library"))

        notices = NoticePreferencesResponse.from_dict(d.pop("notices"))

        pages = PageViewsModel.from_dict(d.pop("pages"))

        shell = ShellPreferencesModel.from_dict(d.pop("shell"))

        version = cast(Literal[1], d.pop("version"))
        if version != 1:
            raise ValueError(f"version must match const 1, got '{version}'")

        interface_preferences_response = cls(
            display=display,
            library=library,
            notices=notices,
            pages=pages,
            shell=shell,
            version=version,
        )

        interface_preferences_response.additional_properties = d
        return interface_preferences_response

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

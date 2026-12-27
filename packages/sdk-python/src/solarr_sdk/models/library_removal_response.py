from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..models.library_removal_response_state import (
    LibraryRemovalResponseState,
    check_library_removal_response_state,
)
from ..types import UNSET, Unset

if TYPE_CHECKING:
    from ..models.library_removal_title_response import LibraryRemovalTitleResponse


T = TypeVar("T", bound="LibraryRemovalResponse")


@_attrs_define
class LibraryRemovalResponse:
    """One library removal running in the background, or finished (ADR-0088).

    Attributes:
        created (str):
        delete_files (bool):
        ended (None | str):
        failed (int):
        id (str):
        removed (int):
        state (LibraryRemovalResponseState):
        titles (list[LibraryRemovalTitleResponse]):
        total (int):
    """

    created: str
    delete_files: bool
    ended: None | str
    failed: int
    id: str
    removed: int
    state: LibraryRemovalResponseState
    titles: list[LibraryRemovalTitleResponse]
    total: int
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        from ..models.library_removal_title_response import LibraryRemovalTitleResponse  # noqa: PLC0415

        created = self.created

        delete_files = self.delete_files

        ended: None | str
        ended = self.ended

        failed = self.failed

        id = self.id

        removed = self.removed

        state: str = self.state

        titles = []
        for titles_item_data in self.titles:
            titles_item = titles_item_data.to_dict()
            titles.append(titles_item)

        total = self.total

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "created": created,
                "delete_files": delete_files,
                "ended": ended,
                "failed": failed,
                "id": id,
                "removed": removed,
                "state": state,
                "titles": titles,
                "total": total,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.library_removal_title_response import LibraryRemovalTitleResponse  # noqa: PLC0415

        d = dict(src_dict)
        created = d.pop("created")

        delete_files = d.pop("delete_files")

        def _parse_ended(data: object) -> None | str:
            if data is None:
                return data
            return cast(None | str, data)

        ended = _parse_ended(d.pop("ended"))

        failed = d.pop("failed")

        id = d.pop("id")

        removed = d.pop("removed")

        state = check_library_removal_response_state(d.pop("state"))

        titles = []
        _titles = d.pop("titles")
        for titles_item_data in _titles:
            titles_item = LibraryRemovalTitleResponse.from_dict(titles_item_data)

            titles.append(titles_item)

        total = d.pop("total")

        library_removal_response = cls(
            created=created,
            delete_files=delete_files,
            ended=ended,
            failed=failed,
            id=id,
            removed=removed,
            state=state,
            titles=titles,
            total=total,
        )

        library_removal_response.additional_properties = d
        return library_removal_response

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

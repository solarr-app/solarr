from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..models.library_removal_title_response_state import (
    LibraryRemovalTitleResponseState,
    check_library_removal_title_response_state,
)
from ..types import UNSET, Unset

if TYPE_CHECKING:
    from ..models.file_removal_outcome_response import FileRemovalOutcomeResponse


T = TypeVar("T", bound="LibraryRemovalTitleResponse")


@_attrs_define
class LibraryRemovalTitleResponse:
    """Where one title of a background removal stands.

    ``files_done`` of ``files_total`` were handled while its files are deleted.
    ``failed_files`` names only those that could not be: a removal is polled,
    and a series can have hundreds.

        Attributes:
            error (None | str):
            failed_files (list[FileRemovalOutcomeResponse]):
            files_done (int):
            files_total (int):
            key (str):
            owner (str):
            state (LibraryRemovalTitleResponseState):
            target (str):
            title (str):
    """

    error: None | str
    failed_files: list[FileRemovalOutcomeResponse]
    files_done: int
    files_total: int
    key: str
    owner: str
    state: LibraryRemovalTitleResponseState
    target: str
    title: str
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        from ..models.file_removal_outcome_response import FileRemovalOutcomeResponse  # noqa: PLC0415

        error: None | str
        error = self.error

        failed_files = []
        for failed_files_item_data in self.failed_files:
            failed_files_item = failed_files_item_data.to_dict()
            failed_files.append(failed_files_item)

        files_done = self.files_done

        files_total = self.files_total

        key = self.key

        owner = self.owner

        state: str = self.state

        target = self.target

        title = self.title

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "error": error,
                "failed_files": failed_files,
                "files_done": files_done,
                "files_total": files_total,
                "key": key,
                "owner": owner,
                "state": state,
                "target": target,
                "title": title,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.file_removal_outcome_response import FileRemovalOutcomeResponse  # noqa: PLC0415

        d = dict(src_dict)

        def _parse_error(data: object) -> None | str:
            if data is None:
                return data
            return cast(None | str, data)

        error = _parse_error(d.pop("error"))

        failed_files = []
        _failed_files = d.pop("failed_files")
        for failed_files_item_data in _failed_files:
            failed_files_item = FileRemovalOutcomeResponse.from_dict(
                failed_files_item_data
            )

            failed_files.append(failed_files_item)

        files_done = d.pop("files_done")

        files_total = d.pop("files_total")

        key = d.pop("key")

        owner = d.pop("owner")

        state = check_library_removal_title_response_state(d.pop("state"))

        target = d.pop("target")

        title = d.pop("title")

        library_removal_title_response = cls(
            error=error,
            failed_files=failed_files,
            files_done=files_done,
            files_total=files_total,
            key=key,
            owner=owner,
            state=state,
            target=target,
            title=title,
        )

        library_removal_title_response.additional_properties = d
        return library_removal_title_response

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

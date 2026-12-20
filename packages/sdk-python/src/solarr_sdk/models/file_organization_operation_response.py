from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..models.file_organization_operation_response_state import (
    FileOrganizationOperationResponseState,
    check_file_organization_operation_response_state,
)
from ..types import UNSET, Unset

if TYPE_CHECKING:
    from ..models.file_organization_entry_response import FileOrganizationEntryResponse
    from ..models.file_organization_target_response import (
        FileOrganizationTargetResponse,
    )


T = TypeVar("T", bound="FileOrganizationOperationResponse")


@_attrs_define
class FileOrganizationOperationResponse:
    """
    Attributes:
        created (str):
        entries (list[FileOrganizationEntryResponse]):
        id (str):
        job_id (int | None):
        selected_entry_ids (list[str]):
        state (FileOrganizationOperationResponseState):
        target (FileOrganizationTargetResponse):
    """

    created: str
    entries: list[FileOrganizationEntryResponse]
    id: str
    job_id: int | None
    selected_entry_ids: list[str]
    state: FileOrganizationOperationResponseState
    target: FileOrganizationTargetResponse
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        from ..models.file_organization_entry_response import (
            FileOrganizationEntryResponse,  # noqa: PLC0415
        )
        from ..models.file_organization_target_response import (
            FileOrganizationTargetResponse,  # noqa: PLC0415
        )

        created = self.created

        entries = []
        for entries_item_data in self.entries:
            entries_item = entries_item_data.to_dict()
            entries.append(entries_item)

        id = self.id

        job_id: int | None
        job_id = self.job_id

        selected_entry_ids = self.selected_entry_ids

        state: str = self.state

        target = self.target.to_dict()

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "created": created,
                "entries": entries,
                "id": id,
                "job_id": job_id,
                "selected_entry_ids": selected_entry_ids,
                "state": state,
                "target": target,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.file_organization_entry_response import (
            FileOrganizationEntryResponse,  # noqa: PLC0415
        )
        from ..models.file_organization_target_response import (
            FileOrganizationTargetResponse,  # noqa: PLC0415
        )

        d = dict(src_dict)
        created = d.pop("created")

        entries = []
        _entries = d.pop("entries")
        for entries_item_data in _entries:
            entries_item = FileOrganizationEntryResponse.from_dict(entries_item_data)

            entries.append(entries_item)

        id = d.pop("id")

        def _parse_job_id(data: object) -> int | None:
            if data is None:
                return data
            return cast(int | None, data)

        job_id = _parse_job_id(d.pop("job_id"))

        selected_entry_ids = cast(list[str], d.pop("selected_entry_ids"))

        state = check_file_organization_operation_response_state(d.pop("state"))

        target = FileOrganizationTargetResponse.from_dict(d.pop("target"))

        file_organization_operation_response = cls(
            created=created,
            entries=entries,
            id=id,
            job_id=job_id,
            selected_entry_ids=selected_entry_ids,
            state=state,
            target=target,
        )

        file_organization_operation_response.additional_properties = d
        return file_organization_operation_response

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

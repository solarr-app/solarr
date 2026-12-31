from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..models.import_candidate_response_status import (
    ImportCandidateResponseStatus,
    check_import_candidate_response_status,
)
from ..types import UNSET, Unset

T = TypeVar("T", bound="ImportCandidateResponse")


@_attrs_define
class ImportCandidateResponse:
    """
    Attributes:
        disabled (bool):
        id (str):
        status (ImportCandidateResponseStatus):
        username (str):
        linked_user_id (int | None | Unset):
        linked_username (None | str | Unset):
    """

    disabled: bool
    id: str
    status: ImportCandidateResponseStatus
    username: str
    linked_user_id: int | None | Unset = UNSET
    linked_username: None | str | Unset = UNSET
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        disabled = self.disabled

        id = self.id

        status: str = self.status

        username = self.username

        linked_user_id: int | None | Unset
        if isinstance(self.linked_user_id, Unset):
            linked_user_id = UNSET
        else:
            linked_user_id = self.linked_user_id

        linked_username: None | str | Unset
        if isinstance(self.linked_username, Unset):
            linked_username = UNSET
        else:
            linked_username = self.linked_username

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "disabled": disabled,
                "id": id,
                "status": status,
                "username": username,
            }
        )
        if linked_user_id is not UNSET:
            field_dict["linked_user_id"] = linked_user_id
        if linked_username is not UNSET:
            field_dict["linked_username"] = linked_username

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        disabled = d.pop("disabled")

        id = d.pop("id")

        status = check_import_candidate_response_status(d.pop("status"))

        username = d.pop("username")

        def _parse_linked_user_id(data: object) -> int | None | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(int | None | Unset, data)

        linked_user_id = _parse_linked_user_id(d.pop("linked_user_id", UNSET))

        def _parse_linked_username(data: object) -> None | str | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(None | str | Unset, data)

        linked_username = _parse_linked_username(d.pop("linked_username", UNSET))

        import_candidate_response = cls(
            disabled=disabled,
            id=id,
            status=status,
            username=username,
            linked_user_id=linked_user_id,
            linked_username=linked_username,
        )

        import_candidate_response.additional_properties = d
        return import_candidate_response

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

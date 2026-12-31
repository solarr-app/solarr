from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..models.requestable_person_credit_response_department import (
    RequestablePersonCreditResponseDepartment,
    check_requestable_person_credit_response_department,
)
from ..types import UNSET, Unset

if TYPE_CHECKING:
    from ..models.request_candidate_response import RequestCandidateResponse


T = TypeVar("T", bound="RequestablePersonCreditResponse")


@_attrs_define
class RequestablePersonCreditResponse:
    """
    Attributes:
        department (RequestablePersonCreditResponseDepartment):
        popularity (float | None):
        role (str):
        title (RequestCandidateResponse):
    """

    department: RequestablePersonCreditResponseDepartment
    popularity: float | None
    role: str
    title: RequestCandidateResponse
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        from ..models.request_candidate_response import RequestCandidateResponse  # noqa: PLC0415

        department: str = self.department

        popularity: float | None
        popularity = self.popularity

        role = self.role

        title = self.title.to_dict()

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "department": department,
                "popularity": popularity,
                "role": role,
                "title": title,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.request_candidate_response import RequestCandidateResponse  # noqa: PLC0415

        d = dict(src_dict)
        department = check_requestable_person_credit_response_department(
            d.pop("department")
        )

        def _parse_popularity(data: object) -> float | None:
            if data is None:
                return data
            return cast(float | None, data)

        popularity = _parse_popularity(d.pop("popularity"))

        role = d.pop("role")

        title = RequestCandidateResponse.from_dict(d.pop("title"))

        requestable_person_credit_response = cls(
            department=department,
            popularity=popularity,
            role=role,
            title=title,
        )

        requestable_person_credit_response.additional_properties = d
        return requestable_person_credit_response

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

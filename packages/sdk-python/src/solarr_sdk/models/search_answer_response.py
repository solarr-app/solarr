from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

if TYPE_CHECKING:
    from ..models.metadata_candidate_response import MetadataCandidateResponse
    from ..models.unavailable_kind_response import UnavailableKindResponse


T = TypeVar("T", bound="SearchAnswerResponse")


@_attrs_define
class SearchAnswerResponse:
    """One search across every media kind this host can add.

    Attributes:
        candidates (list[MetadataCandidateResponse]):
        searched (list[str]):
        term (str):
        unavailable (list[UnavailableKindResponse]):
    """

    candidates: list[MetadataCandidateResponse]
    searched: list[str]
    term: str
    unavailable: list[UnavailableKindResponse]
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        from ..models.metadata_candidate_response import MetadataCandidateResponse  # noqa: PLC0415
        from ..models.unavailable_kind_response import UnavailableKindResponse  # noqa: PLC0415

        candidates = []
        for candidates_item_data in self.candidates:
            candidates_item = candidates_item_data.to_dict()
            candidates.append(candidates_item)

        searched = self.searched

        term = self.term

        unavailable = []
        for unavailable_item_data in self.unavailable:
            unavailable_item = unavailable_item_data.to_dict()
            unavailable.append(unavailable_item)

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "candidates": candidates,
                "searched": searched,
                "term": term,
                "unavailable": unavailable,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.metadata_candidate_response import MetadataCandidateResponse  # noqa: PLC0415
        from ..models.unavailable_kind_response import UnavailableKindResponse  # noqa: PLC0415

        d = dict(src_dict)
        candidates = []
        _candidates = d.pop("candidates")
        for candidates_item_data in _candidates:
            candidates_item = MetadataCandidateResponse.from_dict(candidates_item_data)

            candidates.append(candidates_item)

        searched = cast(list[str], d.pop("searched"))

        term = d.pop("term")

        unavailable = []
        _unavailable = d.pop("unavailable")
        for unavailable_item_data in _unavailable:
            unavailable_item = UnavailableKindResponse.from_dict(unavailable_item_data)

            unavailable.append(unavailable_item)

        search_answer_response = cls(
            candidates=candidates,
            searched=searched,
            term=term,
            unavailable=unavailable,
        )

        search_answer_response.additional_properties = d
        return search_answer_response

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

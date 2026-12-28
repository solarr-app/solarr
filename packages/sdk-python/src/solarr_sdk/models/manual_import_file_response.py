from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..models.manual_import_file_response_match import (
    ManualImportFileResponseMatch,
    check_manual_import_file_response_match,
)
from ..types import UNSET, Unset

if TYPE_CHECKING:
    from ..models.manual_import_candidate_response import ManualImportCandidateResponse
    from ..models.manual_import_part_response import ManualImportPartResponse
    from ..models.manual_import_preview_response import ManualImportPreviewResponse
    from ..models.manual_import_reading_response import ManualImportReadingResponse


T = TypeVar("T", bound="ManualImportFileResponse")


@_attrs_define
class ManualImportFileResponse:
    """One importable unit below the scanned folder, with its reading.

    A unit is one file, or the files of one item: ``path`` is then the first,
    ``size`` their total and ``parts`` lists them. ``reason`` says why a person
    must look, when the files say so.

        Attributes:
            candidates (list[ManualImportCandidateResponse]):
            match (ManualImportFileResponseMatch):
            parts (list[ManualImportPartResponse]):
            path (str):
            proposal (ManualImportPreviewResponse | None):
            reading (ManualImportReadingResponse | None):
            reason (str):
            size (int):
    """

    candidates: list[ManualImportCandidateResponse]
    match: ManualImportFileResponseMatch
    parts: list[ManualImportPartResponse]
    path: str
    proposal: ManualImportPreviewResponse | None
    reading: ManualImportReadingResponse | None
    reason: str
    size: int
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        from ..models.manual_import_candidate_response import (
            ManualImportCandidateResponse,  # noqa: PLC0415
        )
        from ..models.manual_import_part_response import ManualImportPartResponse  # noqa: PLC0415
        from ..models.manual_import_preview_response import ManualImportPreviewResponse  # noqa: PLC0415
        from ..models.manual_import_reading_response import ManualImportReadingResponse  # noqa: PLC0415

        candidates = []
        for candidates_item_data in self.candidates:
            candidates_item = candidates_item_data.to_dict()
            candidates.append(candidates_item)

        match: str = self.match

        parts = []
        for parts_item_data in self.parts:
            parts_item = parts_item_data.to_dict()
            parts.append(parts_item)

        path = self.path

        proposal: dict[str, Any] | None
        if isinstance(self.proposal, ManualImportPreviewResponse):
            proposal = self.proposal.to_dict()
        else:
            proposal = self.proposal

        reading: dict[str, Any] | None
        if isinstance(self.reading, ManualImportReadingResponse):
            reading = self.reading.to_dict()
        else:
            reading = self.reading

        reason = self.reason

        size = self.size

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "candidates": candidates,
                "match": match,
                "parts": parts,
                "path": path,
                "proposal": proposal,
                "reading": reading,
                "reason": reason,
                "size": size,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.manual_import_candidate_response import (
            ManualImportCandidateResponse,  # noqa: PLC0415
        )
        from ..models.manual_import_part_response import ManualImportPartResponse  # noqa: PLC0415
        from ..models.manual_import_preview_response import ManualImportPreviewResponse  # noqa: PLC0415
        from ..models.manual_import_reading_response import ManualImportReadingResponse  # noqa: PLC0415

        d = dict(src_dict)
        candidates = []
        _candidates = d.pop("candidates")
        for candidates_item_data in _candidates:
            candidates_item = ManualImportCandidateResponse.from_dict(
                candidates_item_data
            )

            candidates.append(candidates_item)

        match = check_manual_import_file_response_match(d.pop("match"))

        parts = []
        _parts = d.pop("parts")
        for parts_item_data in _parts:
            parts_item = ManualImportPartResponse.from_dict(parts_item_data)

            parts.append(parts_item)

        path = d.pop("path")

        def _parse_proposal(data: object) -> ManualImportPreviewResponse | None:
            if data is None:
                return data
            try:
                if not isinstance(data, dict):
                    raise TypeError()
                proposal_type_0 = ManualImportPreviewResponse.from_dict(data)

                return proposal_type_0
            except (TypeError, ValueError, AttributeError, KeyError):
                pass
            return cast(ManualImportPreviewResponse | None, data)

        proposal = _parse_proposal(d.pop("proposal"))

        def _parse_reading(data: object) -> ManualImportReadingResponse | None:
            if data is None:
                return data
            try:
                if not isinstance(data, dict):
                    raise TypeError()
                reading_type_0 = ManualImportReadingResponse.from_dict(data)

                return reading_type_0
            except (TypeError, ValueError, AttributeError, KeyError):
                pass
            return cast(ManualImportReadingResponse | None, data)

        reading = _parse_reading(d.pop("reading"))

        reason = d.pop("reason")

        size = d.pop("size")

        manual_import_file_response = cls(
            candidates=candidates,
            match=match,
            parts=parts,
            path=path,
            proposal=proposal,
            reading=reading,
            reason=reason,
            size=size,
        )

        manual_import_file_response.additional_properties = d
        return manual_import_file_response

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

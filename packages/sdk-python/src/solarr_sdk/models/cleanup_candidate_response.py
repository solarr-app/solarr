from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..models.cleanup_candidate_response_preset import (
    CleanupCandidateResponsePreset,
    check_cleanup_candidate_response_preset,
)
from ..models.cleanup_candidate_response_status import (
    CleanupCandidateResponseStatus,
    check_cleanup_candidate_response_status,
)
from ..models.cleanup_candidate_response_verdict import (
    CleanupCandidateResponseVerdict,
    check_cleanup_candidate_response_verdict,
)
from ..types import UNSET, Unset

if TYPE_CHECKING:
    from ..models.cleanup_target_response import CleanupTargetResponse


T = TypeVar("T", bound="CleanupCandidateResponse")


@_attrs_define
class CleanupCandidateResponse:
    """
    Attributes:
        added_at (None | str):
        age_days (int | None):
        excluded (bool):
        external_id (None | str):
        file_count (int):
        match_reason (str):
        preset (CleanupCandidateResponsePreset):
        reason (str):
        size_bytes (int):
        status (CleanupCandidateResponseStatus):
        target (CleanupTargetResponse):
        title (str):
        verdict (CleanupCandidateResponseVerdict):
        verdict_reason (str):
    """

    added_at: None | str
    age_days: int | None
    excluded: bool
    external_id: None | str
    file_count: int
    match_reason: str
    preset: CleanupCandidateResponsePreset
    reason: str
    size_bytes: int
    status: CleanupCandidateResponseStatus
    target: CleanupTargetResponse
    title: str
    verdict: CleanupCandidateResponseVerdict
    verdict_reason: str
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        from ..models.cleanup_target_response import CleanupTargetResponse  # noqa: PLC0415

        added_at: None | str
        added_at = self.added_at

        age_days: int | None
        age_days = self.age_days

        excluded = self.excluded

        external_id: None | str
        external_id = self.external_id

        file_count = self.file_count

        match_reason = self.match_reason

        preset: str = self.preset

        reason = self.reason

        size_bytes = self.size_bytes

        status: str = self.status

        target = self.target.to_dict()

        title = self.title

        verdict: str = self.verdict

        verdict_reason = self.verdict_reason

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "added_at": added_at,
                "age_days": age_days,
                "excluded": excluded,
                "external_id": external_id,
                "file_count": file_count,
                "match_reason": match_reason,
                "preset": preset,
                "reason": reason,
                "size_bytes": size_bytes,
                "status": status,
                "target": target,
                "title": title,
                "verdict": verdict,
                "verdict_reason": verdict_reason,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.cleanup_target_response import CleanupTargetResponse  # noqa: PLC0415

        d = dict(src_dict)

        def _parse_added_at(data: object) -> None | str:
            if data is None:
                return data
            return cast(None | str, data)

        added_at = _parse_added_at(d.pop("added_at"))

        def _parse_age_days(data: object) -> int | None:
            if data is None:
                return data
            return cast(int | None, data)

        age_days = _parse_age_days(d.pop("age_days"))

        excluded = d.pop("excluded")

        def _parse_external_id(data: object) -> None | str:
            if data is None:
                return data
            return cast(None | str, data)

        external_id = _parse_external_id(d.pop("external_id"))

        file_count = d.pop("file_count")

        match_reason = d.pop("match_reason")

        preset = check_cleanup_candidate_response_preset(d.pop("preset"))

        reason = d.pop("reason")

        size_bytes = d.pop("size_bytes")

        status = check_cleanup_candidate_response_status(d.pop("status"))

        target = CleanupTargetResponse.from_dict(d.pop("target"))

        title = d.pop("title")

        verdict = check_cleanup_candidate_response_verdict(d.pop("verdict"))

        verdict_reason = d.pop("verdict_reason")

        cleanup_candidate_response = cls(
            added_at=added_at,
            age_days=age_days,
            excluded=excluded,
            external_id=external_id,
            file_count=file_count,
            match_reason=match_reason,
            preset=preset,
            reason=reason,
            size_bytes=size_bytes,
            status=status,
            target=target,
            title=title,
            verdict=verdict,
            verdict_reason=verdict_reason,
        )

        cleanup_candidate_response.additional_properties = d
        return cleanup_candidate_response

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

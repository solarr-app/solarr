from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

if TYPE_CHECKING:
    from ..models.cleanup_candidate_response import CleanupCandidateResponse
    from ..models.cleanup_scan_response import CleanupScanResponse


T = TypeVar("T", bound="CleanupCandidatePageResponse")


@_attrs_define
class CleanupCandidatePageResponse:
    """
    Attributes:
        items (list[CleanupCandidateResponse]):
        limit (int):
        offset (int):
        scan (CleanupScanResponse):
        total (int):
    """

    items: list[CleanupCandidateResponse]
    limit: int
    offset: int
    scan: CleanupScanResponse
    total: int
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        from ..models.cleanup_candidate_response import CleanupCandidateResponse  # noqa: PLC0415
        from ..models.cleanup_scan_response import CleanupScanResponse  # noqa: PLC0415

        items = []
        for items_item_data in self.items:
            items_item = items_item_data.to_dict()
            items.append(items_item)

        limit = self.limit

        offset = self.offset

        scan = self.scan.to_dict()

        total = self.total

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "items": items,
                "limit": limit,
                "offset": offset,
                "scan": scan,
                "total": total,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.cleanup_candidate_response import CleanupCandidateResponse  # noqa: PLC0415
        from ..models.cleanup_scan_response import CleanupScanResponse  # noqa: PLC0415

        d = dict(src_dict)
        items = []
        _items = d.pop("items")
        for items_item_data in _items:
            items_item = CleanupCandidateResponse.from_dict(items_item_data)

            items.append(items_item)

        limit = d.pop("limit")

        offset = d.pop("offset")

        scan = CleanupScanResponse.from_dict(d.pop("scan"))

        total = d.pop("total")

        cleanup_candidate_page_response = cls(
            items=items,
            limit=limit,
            offset=offset,
            scan=scan,
            total=total,
        )

        cleanup_candidate_page_response.additional_properties = d
        return cleanup_candidate_page_response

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

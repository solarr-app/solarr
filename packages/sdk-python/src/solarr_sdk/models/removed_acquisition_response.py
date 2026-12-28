from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

if TYPE_CHECKING:
    from ..models.queue_row_response import QueueRowResponse


T = TypeVar("T", bound="RemovedAcquisitionResponse")


@_attrs_define
class RemovedAcquisitionResponse:
    """What clearing one queue entry did, including what it could not do.

    Attributes:
        acquisition (QueueRowResponse): An acquisition with its rejections.

            ``GET /api/v1/acquisitions`` lists acquisitions without them
            (``AcquisitionRowResponse``): about 150 rows each, they made the whole list
            an unbounded read.
        deleted_data (bool):
        detached (str):
        left_behind (str):
        removed (bool):
    """

    acquisition: QueueRowResponse
    deleted_data: bool
    detached: str
    left_behind: str
    removed: bool
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        from ..models.queue_row_response import QueueRowResponse  # noqa: PLC0415

        acquisition = self.acquisition.to_dict()

        deleted_data = self.deleted_data

        detached = self.detached

        left_behind = self.left_behind

        removed = self.removed

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "acquisition": acquisition,
                "deleted_data": deleted_data,
                "detached": detached,
                "left_behind": left_behind,
                "removed": removed,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.queue_row_response import QueueRowResponse  # noqa: PLC0415

        d = dict(src_dict)
        acquisition = QueueRowResponse.from_dict(d.pop("acquisition"))

        deleted_data = d.pop("deleted_data")

        detached = d.pop("detached")

        left_behind = d.pop("left_behind")

        removed = d.pop("removed")

        removed_acquisition_response = cls(
            acquisition=acquisition,
            deleted_data=deleted_data,
            detached=detached,
            left_behind=left_behind,
            removed=removed,
        )

        removed_acquisition_response.additional_properties = d
        return removed_acquisition_response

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

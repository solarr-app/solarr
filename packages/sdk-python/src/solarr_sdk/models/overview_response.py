from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

if TYPE_CHECKING:
    from ..models.calendar_row_response import CalendarRowResponse
    from ..models.queue_row_response import QueueRowResponse


T = TypeVar("T", bound="OverviewResponse")


@_attrs_define
class OverviewResponse:
    """The operational home: what is true, and a sample of what needs a person.

    Attributes:
        active (list[QueueRowResponse]):
        downloading (int):
        failed (int):
        failures (list[QueueRowResponse]):
        items (int):
        items_with_files (int):
        missing (int):
        monitored_targets (int):
        targets (int):
        upcoming (list[CalendarRowResponse]):
        upgradeable (int):
    """

    active: list[QueueRowResponse]
    downloading: int
    failed: int
    failures: list[QueueRowResponse]
    items: int
    items_with_files: int
    missing: int
    monitored_targets: int
    targets: int
    upcoming: list[CalendarRowResponse]
    upgradeable: int
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        from ..models.calendar_row_response import CalendarRowResponse  # noqa: PLC0415
        from ..models.queue_row_response import QueueRowResponse  # noqa: PLC0415

        active = []
        for active_item_data in self.active:
            active_item = active_item_data.to_dict()
            active.append(active_item)

        downloading = self.downloading

        failed = self.failed

        failures = []
        for failures_item_data in self.failures:
            failures_item = failures_item_data.to_dict()
            failures.append(failures_item)

        items = self.items

        items_with_files = self.items_with_files

        missing = self.missing

        monitored_targets = self.monitored_targets

        targets = self.targets

        upcoming = []
        for upcoming_item_data in self.upcoming:
            upcoming_item = upcoming_item_data.to_dict()
            upcoming.append(upcoming_item)

        upgradeable = self.upgradeable

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "active": active,
                "downloading": downloading,
                "failed": failed,
                "failures": failures,
                "items": items,
                "items_with_files": items_with_files,
                "missing": missing,
                "monitored_targets": monitored_targets,
                "targets": targets,
                "upcoming": upcoming,
                "upgradeable": upgradeable,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.calendar_row_response import CalendarRowResponse  # noqa: PLC0415
        from ..models.queue_row_response import QueueRowResponse  # noqa: PLC0415

        d = dict(src_dict)
        active = []
        _active = d.pop("active")
        for active_item_data in _active:
            active_item = QueueRowResponse.from_dict(active_item_data)

            active.append(active_item)

        downloading = d.pop("downloading")

        failed = d.pop("failed")

        failures = []
        _failures = d.pop("failures")
        for failures_item_data in _failures:
            failures_item = QueueRowResponse.from_dict(failures_item_data)

            failures.append(failures_item)

        items = d.pop("items")

        items_with_files = d.pop("items_with_files")

        missing = d.pop("missing")

        monitored_targets = d.pop("monitored_targets")

        targets = d.pop("targets")

        upcoming = []
        _upcoming = d.pop("upcoming")
        for upcoming_item_data in _upcoming:
            upcoming_item = CalendarRowResponse.from_dict(upcoming_item_data)

            upcoming.append(upcoming_item)

        upgradeable = d.pop("upgradeable")

        overview_response = cls(
            active=active,
            downloading=downloading,
            failed=failed,
            failures=failures,
            items=items,
            items_with_files=items_with_files,
            missing=missing,
            monitored_targets=monitored_targets,
            targets=targets,
            upcoming=upcoming,
            upgradeable=upgradeable,
        )

        overview_response.additional_properties = d
        return overview_response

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

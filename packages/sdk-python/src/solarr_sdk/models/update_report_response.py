from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..models.update_report_response_status import (
    UpdateReportResponseStatus,
    check_update_report_response_status,
)
from ..types import UNSET, Unset

if TYPE_CHECKING:
    from ..models.release_response import ReleaseResponse


T = TypeVar("T", bound="UpdateReportResponse")


@_attrs_define
class UpdateReportResponse:
    """The running version against the published releases (ADR-0087).

    ``releases`` holds every newer release, newest first. With none, it holds
    the release this version is or was built after. ``unknown`` is a version or
    a release list the host does not have, and ``failed`` a last request that
    did not work, so the rest is what an earlier one found.

        Attributes:
            checked_at (None | str):
            current_version (str):
            development (bool):
            failed (bool):
            latest_published_at (None | str):
            latest_version (None | str):
            releases (list[ReleaseResponse]):
            status (UpdateReportResponseStatus):
    """

    checked_at: None | str
    current_version: str
    development: bool
    failed: bool
    latest_published_at: None | str
    latest_version: None | str
    releases: list[ReleaseResponse]
    status: UpdateReportResponseStatus
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        from ..models.release_response import ReleaseResponse  # noqa: PLC0415

        checked_at: None | str
        checked_at = self.checked_at

        current_version = self.current_version

        development = self.development

        failed = self.failed

        latest_published_at: None | str
        latest_published_at = self.latest_published_at

        latest_version: None | str
        latest_version = self.latest_version

        releases = []
        for releases_item_data in self.releases:
            releases_item = releases_item_data.to_dict()
            releases.append(releases_item)

        status: str = self.status

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "checked_at": checked_at,
                "current_version": current_version,
                "development": development,
                "failed": failed,
                "latest_published_at": latest_published_at,
                "latest_version": latest_version,
                "releases": releases,
                "status": status,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.release_response import ReleaseResponse  # noqa: PLC0415

        d = dict(src_dict)

        def _parse_checked_at(data: object) -> None | str:
            if data is None:
                return data
            return cast(None | str, data)

        checked_at = _parse_checked_at(d.pop("checked_at"))

        current_version = d.pop("current_version")

        development = d.pop("development")

        failed = d.pop("failed")

        def _parse_latest_published_at(data: object) -> None | str:
            if data is None:
                return data
            return cast(None | str, data)

        latest_published_at = _parse_latest_published_at(d.pop("latest_published_at"))

        def _parse_latest_version(data: object) -> None | str:
            if data is None:
                return data
            return cast(None | str, data)

        latest_version = _parse_latest_version(d.pop("latest_version"))

        releases = []
        _releases = d.pop("releases")
        for releases_item_data in _releases:
            releases_item = ReleaseResponse.from_dict(releases_item_data)

            releases.append(releases_item)

        status = check_update_report_response_status(d.pop("status"))

        update_report_response = cls(
            checked_at=checked_at,
            current_version=current_version,
            development=development,
            failed=failed,
            latest_published_at=latest_published_at,
            latest_version=latest_version,
            releases=releases,
            status=status,
        )

        update_report_response.additional_properties = d
        return update_report_response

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

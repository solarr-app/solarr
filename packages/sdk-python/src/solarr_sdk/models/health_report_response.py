from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

if TYPE_CHECKING:
    from ..models.health_check_response import HealthCheckResponse
    from ..models.health_run_response import HealthRunResponse


T = TypeVar("T", bound="HealthReportResponse")


@_attrs_define
class HealthReportResponse:
    """
    Attributes:
        checked_at (None | str):
        checks (list[HealthCheckResponse]):
        run (HealthRunResponse | None):
        running (bool):
        stale_after_seconds (int):
    """

    checked_at: None | str
    checks: list[HealthCheckResponse]
    run: HealthRunResponse | None
    running: bool
    stale_after_seconds: int
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        from ..models.health_check_response import HealthCheckResponse  # noqa: PLC0415
        from ..models.health_run_response import HealthRunResponse  # noqa: PLC0415

        checked_at: None | str
        checked_at = self.checked_at

        checks = []
        for checks_item_data in self.checks:
            checks_item = checks_item_data.to_dict()
            checks.append(checks_item)

        run: dict[str, Any] | None
        if isinstance(self.run, HealthRunResponse):
            run = self.run.to_dict()
        else:
            run = self.run

        running = self.running

        stale_after_seconds = self.stale_after_seconds

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "checked_at": checked_at,
                "checks": checks,
                "run": run,
                "running": running,
                "stale_after_seconds": stale_after_seconds,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.health_check_response import HealthCheckResponse  # noqa: PLC0415
        from ..models.health_run_response import HealthRunResponse  # noqa: PLC0415

        d = dict(src_dict)

        def _parse_checked_at(data: object) -> None | str:
            if data is None:
                return data
            return cast(None | str, data)

        checked_at = _parse_checked_at(d.pop("checked_at"))

        checks = []
        _checks = d.pop("checks")
        for checks_item_data in _checks:
            checks_item = HealthCheckResponse.from_dict(checks_item_data)

            checks.append(checks_item)

        def _parse_run(data: object) -> HealthRunResponse | None:
            if data is None:
                return data
            try:
                if not isinstance(data, dict):
                    raise TypeError()
                run_type_0 = HealthRunResponse.from_dict(data)

                return run_type_0
            except (TypeError, ValueError, AttributeError, KeyError):
                pass
            return cast(HealthRunResponse | None, data)

        run = _parse_run(d.pop("run"))

        running = d.pop("running")

        stale_after_seconds = d.pop("stale_after_seconds")

        health_report_response = cls(
            checked_at=checked_at,
            checks=checks,
            run=run,
            running=running,
            stale_after_seconds=stale_after_seconds,
        )

        health_report_response.additional_properties = d
        return health_report_response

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

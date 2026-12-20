from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

if TYPE_CHECKING:
    from ..models.download_telemetry_response import DownloadTelemetryResponse


T = TypeVar("T", bound="DownloadStatusResponse")


@_attrs_define
class DownloadStatusResponse:
    """A live transfer observation without changing durable queue state.

    ``stalled`` is the client's word that the transfer cannot progress for
    lack of sources; it qualifies ``state`` rather than replacing it (ADR-0064).
    ``seed_goal_met`` is the client's word that it is finished with a completed
    transfer, such as a torrent stopped at its share limit; null when the client
    cannot tell (ADR-0071). An imported entry still bound to its transfer is
    readable too, so removing it with its data can warn while it seeds.

        Attributes:
            available (bool):
            message (str):
            stalled (bool):
            state (None | str):
            telemetry (DownloadTelemetryResponse | None):
            seed_goal_met (bool | None | Unset):
    """

    available: bool
    message: str
    stalled: bool
    state: None | str
    telemetry: DownloadTelemetryResponse | None
    seed_goal_met: bool | None | Unset = UNSET
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        from ..models.download_telemetry_response import DownloadTelemetryResponse  # noqa: PLC0415

        available = self.available

        message = self.message

        stalled = self.stalled

        state: None | str
        state = self.state

        telemetry: dict[str, Any] | None
        if isinstance(self.telemetry, DownloadTelemetryResponse):
            telemetry = self.telemetry.to_dict()
        else:
            telemetry = self.telemetry

        seed_goal_met: bool | None | Unset
        if isinstance(self.seed_goal_met, Unset):
            seed_goal_met = UNSET
        else:
            seed_goal_met = self.seed_goal_met

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "available": available,
                "message": message,
                "stalled": stalled,
                "state": state,
                "telemetry": telemetry,
            }
        )
        if seed_goal_met is not UNSET:
            field_dict["seed_goal_met"] = seed_goal_met

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.download_telemetry_response import DownloadTelemetryResponse  # noqa: PLC0415

        d = dict(src_dict)
        available = d.pop("available")

        message = d.pop("message")

        stalled = d.pop("stalled")

        def _parse_state(data: object) -> None | str:
            if data is None:
                return data
            return cast(None | str, data)

        state = _parse_state(d.pop("state"))

        def _parse_telemetry(data: object) -> DownloadTelemetryResponse | None:
            if data is None:
                return data
            try:
                if not isinstance(data, dict):
                    raise TypeError()
                telemetry_type_0 = DownloadTelemetryResponse.from_dict(data)

                return telemetry_type_0
            except (TypeError, ValueError, AttributeError, KeyError):
                pass
            return cast(DownloadTelemetryResponse | None, data)

        telemetry = _parse_telemetry(d.pop("telemetry"))

        def _parse_seed_goal_met(data: object) -> bool | None | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(bool | None | Unset, data)

        seed_goal_met = _parse_seed_goal_met(d.pop("seed_goal_met", UNSET))

        download_status_response = cls(
            available=available,
            message=message,
            stalled=stalled,
            state=state,
            telemetry=telemetry,
            seed_goal_met=seed_goal_met,
        )

        download_status_response.additional_properties = d
        return download_status_response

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

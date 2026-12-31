from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..models.quick_connect_poll_response_status import (
    QuickConnectPollResponseStatus,
    check_quick_connect_poll_response_status,
)
from ..types import UNSET, Unset

if TYPE_CHECKING:
    from ..models.session_response import SessionResponse


T = TypeVar("T", bound="QuickConnectPollResponse")


@_attrs_define
class QuickConnectPollResponse:
    """
    Attributes:
        status (QuickConnectPollResponseStatus):
        session (None | SessionResponse | Unset):
    """

    status: QuickConnectPollResponseStatus
    session: None | SessionResponse | Unset = UNSET
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        from ..models.session_response import SessionResponse  # noqa: PLC0415

        status: str = self.status

        session: dict[str, Any] | None | Unset
        if isinstance(self.session, Unset):
            session = UNSET
        elif isinstance(self.session, SessionResponse):
            session = self.session.to_dict()
        else:
            session = self.session

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "status": status,
            }
        )
        if session is not UNSET:
            field_dict["session"] = session

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.session_response import SessionResponse  # noqa: PLC0415

        d = dict(src_dict)
        status = check_quick_connect_poll_response_status(d.pop("status"))

        def _parse_session(data: object) -> None | SessionResponse | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            try:
                if not isinstance(data, dict):
                    raise TypeError()
                session_type_0 = SessionResponse.from_dict(data)

                return session_type_0
            except (TypeError, ValueError, AttributeError, KeyError):
                pass
            return cast(None | SessionResponse | Unset, data)

        session = _parse_session(d.pop("session", UNSET))

        quick_connect_poll_response = cls(
            status=status,
            session=session,
        )

        quick_connect_poll_response.additional_properties = d
        return quick_connect_poll_response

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

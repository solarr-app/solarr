from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

if TYPE_CHECKING:
    from ..models.request_allowance_body import RequestAllowanceBody


T = TypeVar("T", bound="BulkUserRequestsBody")


@_attrs_define
class BulkUserRequestsBody:
    """Atomically apply or reset request allowances for multiple requesters.

    Attributes:
        user_ids (list[int]):
        requests (list[RequestAllowanceBody] | None | Unset):
        reset_all_requests (bool | Unset):  Default: False.
        reset_request_kinds (list[str] | None | Unset):
    """

    user_ids: list[int]
    requests: list[RequestAllowanceBody] | None | Unset = UNSET
    reset_all_requests: bool | Unset = False
    reset_request_kinds: list[str] | None | Unset = UNSET

    def to_dict(self) -> dict[str, Any]:
        from ..models.request_allowance_body import RequestAllowanceBody  # noqa: PLC0415

        user_ids = self.user_ids

        requests: list[dict[str, Any]] | None | Unset
        if isinstance(self.requests, Unset):
            requests = UNSET
        elif isinstance(self.requests, list):
            requests = []
            for requests_type_0_item_data in self.requests:
                requests_type_0_item = requests_type_0_item_data.to_dict()
                requests.append(requests_type_0_item)

        else:
            requests = self.requests

        reset_all_requests = self.reset_all_requests

        reset_request_kinds: list[str] | None | Unset
        if isinstance(self.reset_request_kinds, Unset):
            reset_request_kinds = UNSET
        elif isinstance(self.reset_request_kinds, list):
            reset_request_kinds = self.reset_request_kinds

        else:
            reset_request_kinds = self.reset_request_kinds

        field_dict: dict[str, Any] = {}

        field_dict.update(
            {
                "user_ids": user_ids,
            }
        )
        if requests is not UNSET:
            field_dict["requests"] = requests
        if reset_all_requests is not UNSET:
            field_dict["reset_all_requests"] = reset_all_requests
        if reset_request_kinds is not UNSET:
            field_dict["reset_request_kinds"] = reset_request_kinds

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.request_allowance_body import RequestAllowanceBody  # noqa: PLC0415

        d = dict(src_dict)
        user_ids = cast(list[int], d.pop("user_ids"))

        def _parse_requests(data: object) -> list[RequestAllowanceBody] | None | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            try:
                if not isinstance(data, list):
                    raise TypeError()
                requests_type_0 = []
                _requests_type_0 = data
                for requests_type_0_item_data in _requests_type_0:
                    requests_type_0_item = RequestAllowanceBody.from_dict(
                        requests_type_0_item_data
                    )

                    requests_type_0.append(requests_type_0_item)

                return requests_type_0
            except (TypeError, ValueError, AttributeError, KeyError):
                pass
            return cast(list[RequestAllowanceBody] | None | Unset, data)

        requests = _parse_requests(d.pop("requests", UNSET))

        reset_all_requests = d.pop("reset_all_requests", UNSET)

        def _parse_reset_request_kinds(data: object) -> list[str] | None | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            try:
                if not isinstance(data, list):
                    raise TypeError()
                reset_request_kinds_type_0 = cast(list[str], data)

                return reset_request_kinds_type_0
            except (TypeError, ValueError, AttributeError, KeyError):
                pass
            return cast(list[str] | None | Unset, data)

        reset_request_kinds = _parse_reset_request_kinds(
            d.pop("reset_request_kinds", UNSET)
        )

        bulk_user_requests_body = cls(
            user_ids=user_ids,
            requests=requests,
            reset_all_requests=reset_all_requests,
            reset_request_kinds=reset_request_kinds,
        )

        return bulk_user_requests_body

from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

if TYPE_CHECKING:
    from ..models.unlisted_client_response import UnlistedClientResponse
    from ..models.unused_transfer_response import UnusedTransferResponse


T = TypeVar("T", bound="UnusedTransfersResponse")


@_attrs_define
class UnusedTransfersResponse:
    """
    Attributes:
        transfers (list[UnusedTransferResponse]):
        unlisted (list[UnlistedClientResponse]):
    """

    transfers: list[UnusedTransferResponse]
    unlisted: list[UnlistedClientResponse]
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        from ..models.unlisted_client_response import UnlistedClientResponse  # noqa: PLC0415
        from ..models.unused_transfer_response import UnusedTransferResponse  # noqa: PLC0415

        transfers = []
        for transfers_item_data in self.transfers:
            transfers_item = transfers_item_data.to_dict()
            transfers.append(transfers_item)

        unlisted = []
        for unlisted_item_data in self.unlisted:
            unlisted_item = unlisted_item_data.to_dict()
            unlisted.append(unlisted_item)

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "transfers": transfers,
                "unlisted": unlisted,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.unlisted_client_response import UnlistedClientResponse  # noqa: PLC0415
        from ..models.unused_transfer_response import UnusedTransferResponse  # noqa: PLC0415

        d = dict(src_dict)
        transfers = []
        _transfers = d.pop("transfers")
        for transfers_item_data in _transfers:
            transfers_item = UnusedTransferResponse.from_dict(transfers_item_data)

            transfers.append(transfers_item)

        unlisted = []
        _unlisted = d.pop("unlisted")
        for unlisted_item_data in _unlisted:
            unlisted_item = UnlistedClientResponse.from_dict(unlisted_item_data)

            unlisted.append(unlisted_item)

        unused_transfers_response = cls(
            transfers=transfers,
            unlisted=unlisted,
        )

        unused_transfers_response.additional_properties = d
        return unused_transfers_response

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

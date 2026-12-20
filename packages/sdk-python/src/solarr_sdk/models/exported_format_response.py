from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

if TYPE_CHECKING:
    from ..models.exported_format_response_document import (
        ExportedFormatResponseDocument,
    )
    from ..models.specification_loss_response import SpecificationLossResponse


T = TypeVar("T", bound="ExportedFormatResponse")


@_attrs_define
class ExportedFormatResponse:
    """One stored format as an upstream document, and what it could not carry.

    ``document`` is deliberately an open object rather than a declared model.
    It is upstream's own resource shape, key for key, and naming those keys
    here would move upstream's vocabulary into this host's core — the one thing
    the compatibility boundary exists to prevent. The native half of the answer
    — which format this is, and what the document had to leave out — is typed
    like every other native document.

    A condition this surface has no id for is left out of ``document`` and
    named in ``losses``, never written as a condition with no value: upstream
    reads that as "matches everything", which is the opposite of what the
    stored condition says.

        Attributes:
            document (ExportedFormatResponseDocument):
            key (str):
            losses (list[SpecificationLossResponse]):
            name (str):
    """

    document: ExportedFormatResponseDocument
    key: str
    losses: list[SpecificationLossResponse]
    name: str
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        from ..models.exported_format_response_document import (
            ExportedFormatResponseDocument,  # noqa: PLC0415
        )
        from ..models.specification_loss_response import SpecificationLossResponse  # noqa: PLC0415

        document = self.document.to_dict()

        key = self.key

        losses = []
        for losses_item_data in self.losses:
            losses_item = losses_item_data.to_dict()
            losses.append(losses_item)

        name = self.name

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "document": document,
                "key": key,
                "losses": losses,
                "name": name,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.exported_format_response_document import (
            ExportedFormatResponseDocument,  # noqa: PLC0415
        )
        from ..models.specification_loss_response import SpecificationLossResponse  # noqa: PLC0415

        d = dict(src_dict)
        document = ExportedFormatResponseDocument.from_dict(d.pop("document"))

        key = d.pop("key")

        losses = []
        _losses = d.pop("losses")
        for losses_item_data in _losses:
            losses_item = SpecificationLossResponse.from_dict(losses_item_data)

            losses.append(losses_item)

        name = d.pop("name")

        exported_format_response = cls(
            document=document,
            key=key,
            losses=losses,
            name=name,
        )

        exported_format_response.additional_properties = d
        return exported_format_response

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

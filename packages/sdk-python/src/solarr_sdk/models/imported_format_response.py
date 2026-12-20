from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

if TYPE_CHECKING:
    from ..models.specification_loss_response import SpecificationLossResponse


T = TypeVar("T", bound="ImportedFormatResponse")


@_attrs_define
class ImportedFormatResponse:
    """What became of one submitted format document.

    A row exists for every document, stored or not. ``losses`` names each
    condition that did not survive, in the document's own order, and it is
    filled on a stored format as readily as on a refused one: "stored, and here
    is what it lost" is the answer this route exists to make sayable, and it is
    the answer a whole-document refusal cannot give (ADR-0022 Decision 1).

    ``enabled`` is false exactly when ``losses`` is non-empty. What is left of a
    format that lost a condition is a weaker test than its author wrote — it
    matches releases the original refused — so it is stored switched off rather
    than quietly scoring a library with something nobody asked for. The
    document is kept; enabling it is the reader's decision once they have seen
    what it lost.

    ``refusal`` is empty where something was stored, and otherwise one of
    ``nameless``, ``nothing-expressible``, ``already-stored`` or ``refused`` —
    a token for the same reason ``SpecificationLossResponse.reason`` is one.

        Attributes:
            enabled (bool):
            key (str):
            losses (list[SpecificationLossResponse]):
            name (str):
            refusal (str):
            replaced (bool):
            specifications (int):
            stored (bool):
    """

    enabled: bool
    key: str
    losses: list[SpecificationLossResponse]
    name: str
    refusal: str
    replaced: bool
    specifications: int
    stored: bool
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        from ..models.specification_loss_response import SpecificationLossResponse  # noqa: PLC0415

        enabled = self.enabled

        key = self.key

        losses = []
        for losses_item_data in self.losses:
            losses_item = losses_item_data.to_dict()
            losses.append(losses_item)

        name = self.name

        refusal = self.refusal

        replaced = self.replaced

        specifications = self.specifications

        stored = self.stored

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "enabled": enabled,
                "key": key,
                "losses": losses,
                "name": name,
                "refusal": refusal,
                "replaced": replaced,
                "specifications": specifications,
                "stored": stored,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.specification_loss_response import SpecificationLossResponse  # noqa: PLC0415

        d = dict(src_dict)
        enabled = d.pop("enabled")

        key = d.pop("key")

        losses = []
        _losses = d.pop("losses")
        for losses_item_data in _losses:
            losses_item = SpecificationLossResponse.from_dict(losses_item_data)

            losses.append(losses_item)

        name = d.pop("name")

        refusal = d.pop("refusal")

        replaced = d.pop("replaced")

        specifications = d.pop("specifications")

        stored = d.pop("stored")

        imported_format_response = cls(
            enabled=enabled,
            key=key,
            losses=losses,
            name=name,
            refusal=refusal,
            replaced=replaced,
            specifications=specifications,
            stored=stored,
        )

        imported_format_response.additional_properties = d
        return imported_format_response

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

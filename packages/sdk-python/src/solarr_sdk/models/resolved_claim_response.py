from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

if TYPE_CHECKING:
    from ..models.interpretation_response import InterpretationResponse


T = TypeVar("T", bound="ResolvedClaimResponse")


@_attrs_define
class ResolvedClaimResponse:
    """One target a release could belong to, and the reading that says so.

    The interpretation travels with the claim rather than beside it: two
    targets can claim one name under two different readings, and a client
    showing the claims without them would be showing a conclusion with its
    reasoning removed.

        Attributes:
            interpretation (InterpretationResponse): One way of reading a release name, stated in full.

                A name can be read more than one way — ``One Piece - 1174`` is an absolute
                number and also an S11E74 — so the host answers with readings rather than
                with a reading. Every field here is what this particular reading claims,
                not a merged best guess across all of them.
            item_labels (list[str]):
            items (list[str]):
            target (str):
            title (str):
    """

    interpretation: InterpretationResponse
    item_labels: list[str]
    items: list[str]
    target: str
    title: str
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        from ..models.interpretation_response import InterpretationResponse  # noqa: PLC0415

        interpretation = self.interpretation.to_dict()

        item_labels = self.item_labels

        items = self.items

        target = self.target

        title = self.title

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "interpretation": interpretation,
                "item_labels": item_labels,
                "items": items,
                "target": target,
                "title": title,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.interpretation_response import InterpretationResponse  # noqa: PLC0415

        d = dict(src_dict)
        interpretation = InterpretationResponse.from_dict(d.pop("interpretation"))

        item_labels = cast(list[str], d.pop("item_labels"))

        items = cast(list[str], d.pop("items"))

        target = d.pop("target")

        title = d.pop("title")

        resolved_claim_response = cls(
            interpretation=interpretation,
            item_labels=item_labels,
            items=items,
            target=target,
            title=title,
        )

        resolved_claim_response.additional_properties = d
        return resolved_claim_response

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

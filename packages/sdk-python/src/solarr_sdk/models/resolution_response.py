from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

if TYPE_CHECKING:
    from ..models.interpretation_response import InterpretationResponse
    from ..models.resolved_claim_response import ResolvedClaimResponse


T = TypeVar("T", bound="ResolutionResponse")


@_attrs_define
class ResolutionResponse:
    """What the host makes of one name: how it reads, and what it could be.

    Two answers in one document, because they answer different questions.
    ``neutral_interpretations`` is the parser alone, knowing nothing about this
    library — the readings of the name itself. ``claims`` is what the library's
    media modules did with those readings, and an empty list there beside a
    full list of interpretations is the informative case: the name parsed fine
    and nothing here matches it.

    ``mode`` echoes whether the input was read as a release name or as a path,
    so an answer is self-describing once it is away from the request.

        Attributes:
            claims (list[ResolvedClaimResponse]):
            input_ (str):
            mode (str):
            neutral_interpretations (list[InterpretationResponse]):
    """

    claims: list[ResolvedClaimResponse]
    input_: str
    mode: str
    neutral_interpretations: list[InterpretationResponse]
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        from ..models.interpretation_response import InterpretationResponse  # noqa: PLC0415
        from ..models.resolved_claim_response import ResolvedClaimResponse  # noqa: PLC0415

        claims = []
        for claims_item_data in self.claims:
            claims_item = claims_item_data.to_dict()
            claims.append(claims_item)

        input_ = self.input_

        mode = self.mode

        neutral_interpretations = []
        for neutral_interpretations_item_data in self.neutral_interpretations:
            neutral_interpretations_item = neutral_interpretations_item_data.to_dict()
            neutral_interpretations.append(neutral_interpretations_item)

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "claims": claims,
                "input": input_,
                "mode": mode,
                "neutral_interpretations": neutral_interpretations,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.interpretation_response import InterpretationResponse  # noqa: PLC0415
        from ..models.resolved_claim_response import ResolvedClaimResponse  # noqa: PLC0415

        d = dict(src_dict)
        claims = []
        _claims = d.pop("claims")
        for claims_item_data in _claims:
            claims_item = ResolvedClaimResponse.from_dict(claims_item_data)

            claims.append(claims_item)

        input_ = d.pop("input")

        mode = d.pop("mode")

        neutral_interpretations = []
        _neutral_interpretations = d.pop("neutral_interpretations")
        for neutral_interpretations_item_data in _neutral_interpretations:
            neutral_interpretations_item = InterpretationResponse.from_dict(
                neutral_interpretations_item_data
            )

            neutral_interpretations.append(neutral_interpretations_item)

        resolution_response = cls(
            claims=claims,
            input_=input_,
            mode=mode,
            neutral_interpretations=neutral_interpretations,
        )

        resolution_response.additional_properties = d
        return resolution_response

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

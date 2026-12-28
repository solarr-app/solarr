from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

if TYPE_CHECKING:
    from ..models.quality_profile_response_format_scores import (
        QualityProfileResponseFormatScores,
    )


T = TypeVar("T", bound="QualityProfileResponse")


@_attrs_define
class QualityProfileResponse:
    """One media-kind-blind selection policy over quality definitions.

    Attributes:
        cutoff (None | str):
        cutoff_format_score (int):
        domain (str):
        format_scores (QualityProfileResponseFormatScores):
        groups (list[list[str]]):
        id (int | None):
        key (str):
        language (None | str):
        min_format_score (int):
        min_upgrade_format_score (int):
        name (str):
        upgrade_allowed (bool):
    """

    cutoff: None | str
    cutoff_format_score: int
    domain: str
    format_scores: QualityProfileResponseFormatScores
    groups: list[list[str]]
    id: int | None
    key: str
    language: None | str
    min_format_score: int
    min_upgrade_format_score: int
    name: str
    upgrade_allowed: bool
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        from ..models.quality_profile_response_format_scores import (
            QualityProfileResponseFormatScores,  # noqa: PLC0415
        )

        cutoff: None | str
        cutoff = self.cutoff

        cutoff_format_score = self.cutoff_format_score

        domain = self.domain

        format_scores = self.format_scores.to_dict()

        groups = []
        for groups_item_data in self.groups:
            groups_item = groups_item_data

            groups.append(groups_item)

        id: int | None
        id = self.id

        key = self.key

        language: None | str
        language = self.language

        min_format_score = self.min_format_score

        min_upgrade_format_score = self.min_upgrade_format_score

        name = self.name

        upgrade_allowed = self.upgrade_allowed

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "cutoff": cutoff,
                "cutoff_format_score": cutoff_format_score,
                "domain": domain,
                "format_scores": format_scores,
                "groups": groups,
                "id": id,
                "key": key,
                "language": language,
                "min_format_score": min_format_score,
                "min_upgrade_format_score": min_upgrade_format_score,
                "name": name,
                "upgrade_allowed": upgrade_allowed,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.quality_profile_response_format_scores import (
            QualityProfileResponseFormatScores,  # noqa: PLC0415
        )

        d = dict(src_dict)

        def _parse_cutoff(data: object) -> None | str:
            if data is None:
                return data
            return cast(None | str, data)

        cutoff = _parse_cutoff(d.pop("cutoff"))

        cutoff_format_score = d.pop("cutoff_format_score")

        domain = d.pop("domain")

        format_scores = QualityProfileResponseFormatScores.from_dict(
            d.pop("format_scores")
        )

        groups = []
        _groups = d.pop("groups")
        for groups_item_data in _groups:
            groups_item = cast(list[str], groups_item_data)

            groups.append(groups_item)

        def _parse_id(data: object) -> int | None:
            if data is None:
                return data
            return cast(int | None, data)

        id = _parse_id(d.pop("id"))

        key = d.pop("key")

        def _parse_language(data: object) -> None | str:
            if data is None:
                return data
            return cast(None | str, data)

        language = _parse_language(d.pop("language"))

        min_format_score = d.pop("min_format_score")

        min_upgrade_format_score = d.pop("min_upgrade_format_score")

        name = d.pop("name")

        upgrade_allowed = d.pop("upgrade_allowed")

        quality_profile_response = cls(
            cutoff=cutoff,
            cutoff_format_score=cutoff_format_score,
            domain=domain,
            format_scores=format_scores,
            groups=groups,
            id=id,
            key=key,
            language=language,
            min_format_score=min_format_score,
            min_upgrade_format_score=min_upgrade_format_score,
            name=name,
            upgrade_allowed=upgrade_allowed,
        )

        quality_profile_response.additional_properties = d
        return quality_profile_response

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

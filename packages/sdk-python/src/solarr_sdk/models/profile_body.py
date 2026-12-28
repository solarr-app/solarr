from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

if TYPE_CHECKING:
    from ..models.profile_body_format_scores import ProfileBodyFormatScores


T = TypeVar("T", bound="ProfileBody")


@_attrs_define
class ProfileBody:
    """
    Attributes:
        groups (list[list[str]]):
        name (str):
        cutoff (None | str | Unset):
        cutoff_format_score (int | Unset):  Default: 0.
        domain (None | str | Unset):
        format_scores (ProfileBodyFormatScores | Unset):
        key (None | str | Unset):
        language (None | str | Unset):
        min_format_score (int | Unset):  Default: 0.
        min_upgrade_format_score (int | Unset):  Default: 1.
        upgrade_allowed (bool | Unset):  Default: True.
    """

    groups: list[list[str]]
    name: str
    cutoff: None | str | Unset = UNSET
    cutoff_format_score: int | Unset = 0
    domain: None | str | Unset = UNSET
    format_scores: ProfileBodyFormatScores | Unset = UNSET
    key: None | str | Unset = UNSET
    language: None | str | Unset = UNSET
    min_format_score: int | Unset = 0
    min_upgrade_format_score: int | Unset = 1
    upgrade_allowed: bool | Unset = True
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        from ..models.profile_body_format_scores import ProfileBodyFormatScores  # noqa: PLC0415

        groups = []
        for groups_item_data in self.groups:
            groups_item = groups_item_data

            groups.append(groups_item)

        name = self.name

        cutoff: None | str | Unset
        if isinstance(self.cutoff, Unset):
            cutoff = UNSET
        else:
            cutoff = self.cutoff

        cutoff_format_score = self.cutoff_format_score

        domain: None | str | Unset
        if isinstance(self.domain, Unset):
            domain = UNSET
        else:
            domain = self.domain

        format_scores: dict[str, Any] | Unset = UNSET
        if not isinstance(self.format_scores, Unset):
            format_scores = self.format_scores.to_dict()

        key: None | str | Unset
        if isinstance(self.key, Unset):
            key = UNSET
        else:
            key = self.key

        language: None | str | Unset
        if isinstance(self.language, Unset):
            language = UNSET
        else:
            language = self.language

        min_format_score = self.min_format_score

        min_upgrade_format_score = self.min_upgrade_format_score

        upgrade_allowed = self.upgrade_allowed

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "groups": groups,
                "name": name,
            }
        )
        if cutoff is not UNSET:
            field_dict["cutoff"] = cutoff
        if cutoff_format_score is not UNSET:
            field_dict["cutoff_format_score"] = cutoff_format_score
        if domain is not UNSET:
            field_dict["domain"] = domain
        if format_scores is not UNSET:
            field_dict["format_scores"] = format_scores
        if key is not UNSET:
            field_dict["key"] = key
        if language is not UNSET:
            field_dict["language"] = language
        if min_format_score is not UNSET:
            field_dict["min_format_score"] = min_format_score
        if min_upgrade_format_score is not UNSET:
            field_dict["min_upgrade_format_score"] = min_upgrade_format_score
        if upgrade_allowed is not UNSET:
            field_dict["upgrade_allowed"] = upgrade_allowed

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.profile_body_format_scores import ProfileBodyFormatScores  # noqa: PLC0415

        d = dict(src_dict)
        groups = []
        _groups = d.pop("groups")
        for groups_item_data in _groups:
            groups_item = cast(list[str], groups_item_data)

            groups.append(groups_item)

        name = d.pop("name")

        def _parse_cutoff(data: object) -> None | str | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(None | str | Unset, data)

        cutoff = _parse_cutoff(d.pop("cutoff", UNSET))

        cutoff_format_score = d.pop("cutoff_format_score", UNSET)

        def _parse_domain(data: object) -> None | str | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(None | str | Unset, data)

        domain = _parse_domain(d.pop("domain", UNSET))

        _format_scores = d.pop("format_scores", UNSET)
        format_scores: ProfileBodyFormatScores | Unset
        if isinstance(_format_scores, Unset):
            format_scores = UNSET
        else:
            format_scores = ProfileBodyFormatScores.from_dict(_format_scores)

        def _parse_key(data: object) -> None | str | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(None | str | Unset, data)

        key = _parse_key(d.pop("key", UNSET))

        def _parse_language(data: object) -> None | str | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(None | str | Unset, data)

        language = _parse_language(d.pop("language", UNSET))

        min_format_score = d.pop("min_format_score", UNSET)

        min_upgrade_format_score = d.pop("min_upgrade_format_score", UNSET)

        upgrade_allowed = d.pop("upgrade_allowed", UNSET)

        profile_body = cls(
            groups=groups,
            name=name,
            cutoff=cutoff,
            cutoff_format_score=cutoff_format_score,
            domain=domain,
            format_scores=format_scores,
            key=key,
            language=language,
            min_format_score=min_format_score,
            min_upgrade_format_score=min_upgrade_format_score,
            upgrade_allowed=upgrade_allowed,
        )

        profile_body.additional_properties = d
        return profile_body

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

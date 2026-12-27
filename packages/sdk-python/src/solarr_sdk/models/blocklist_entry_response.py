from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

T = TypeVar("T", bound="BlocklistEntryResponse")


@_attrs_define
class BlocklistEntryResponse:
    """One refused release for one target (ADR-0046).

    ``title`` and ``item_labels`` are the owning module's names, null and empty
    once the target is gone. ``release_title``, ``protocol``, ``indexer``,
    ``size`` and ``info_hash`` are the whole identity the host matches on; no
    download or info URL is ever kept.

        Attributes:
            acquisition (None | str):
            created (str):
            id (str):
            indexer (None | str):
            indexer_name (None | str):
            info_hash (None | str):
            item_labels (list[str]):
            item_summary (str):
            items (list[str]):
            key (str):
            owner (str):
            protocol (str):
            quality (None | str):
            reason (str):
            release_title (str):
            size (int | None):
            target (str):
            title (None | str):
    """

    acquisition: None | str
    created: str
    id: str
    indexer: None | str
    indexer_name: None | str
    info_hash: None | str
    item_labels: list[str]
    item_summary: str
    items: list[str]
    key: str
    owner: str
    protocol: str
    quality: None | str
    reason: str
    release_title: str
    size: int | None
    target: str
    title: None | str
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        acquisition: None | str
        acquisition = self.acquisition

        created = self.created

        id = self.id

        indexer: None | str
        indexer = self.indexer

        indexer_name: None | str
        indexer_name = self.indexer_name

        info_hash: None | str
        info_hash = self.info_hash

        item_labels = self.item_labels

        item_summary = self.item_summary

        items = self.items

        key = self.key

        owner = self.owner

        protocol = self.protocol

        quality: None | str
        quality = self.quality

        reason = self.reason

        release_title = self.release_title

        size: int | None
        size = self.size

        target = self.target

        title: None | str
        title = self.title

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "acquisition": acquisition,
                "created": created,
                "id": id,
                "indexer": indexer,
                "indexer_name": indexer_name,
                "info_hash": info_hash,
                "item_labels": item_labels,
                "item_summary": item_summary,
                "items": items,
                "key": key,
                "owner": owner,
                "protocol": protocol,
                "quality": quality,
                "reason": reason,
                "release_title": release_title,
                "size": size,
                "target": target,
                "title": title,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)

        def _parse_acquisition(data: object) -> None | str:
            if data is None:
                return data
            return cast(None | str, data)

        acquisition = _parse_acquisition(d.pop("acquisition"))

        created = d.pop("created")

        id = d.pop("id")

        def _parse_indexer(data: object) -> None | str:
            if data is None:
                return data
            return cast(None | str, data)

        indexer = _parse_indexer(d.pop("indexer"))

        def _parse_indexer_name(data: object) -> None | str:
            if data is None:
                return data
            return cast(None | str, data)

        indexer_name = _parse_indexer_name(d.pop("indexer_name"))

        def _parse_info_hash(data: object) -> None | str:
            if data is None:
                return data
            return cast(None | str, data)

        info_hash = _parse_info_hash(d.pop("info_hash"))

        item_labels = cast(list[str], d.pop("item_labels"))

        item_summary = d.pop("item_summary")

        items = cast(list[str], d.pop("items"))

        key = d.pop("key")

        owner = d.pop("owner")

        protocol = d.pop("protocol")

        def _parse_quality(data: object) -> None | str:
            if data is None:
                return data
            return cast(None | str, data)

        quality = _parse_quality(d.pop("quality"))

        reason = d.pop("reason")

        release_title = d.pop("release_title")

        def _parse_size(data: object) -> int | None:
            if data is None:
                return data
            return cast(int | None, data)

        size = _parse_size(d.pop("size"))

        target = d.pop("target")

        def _parse_title(data: object) -> None | str:
            if data is None:
                return data
            return cast(None | str, data)

        title = _parse_title(d.pop("title"))

        blocklist_entry_response = cls(
            acquisition=acquisition,
            created=created,
            id=id,
            indexer=indexer,
            indexer_name=indexer_name,
            info_hash=info_hash,
            item_labels=item_labels,
            item_summary=item_summary,
            items=items,
            key=key,
            owner=owner,
            protocol=protocol,
            quality=quality,
            reason=reason,
            release_title=release_title,
            size=size,
            target=target,
            title=title,
        )

        blocklist_entry_response.additional_properties = d
        return blocklist_entry_response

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

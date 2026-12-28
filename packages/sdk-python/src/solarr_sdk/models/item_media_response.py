from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..models.item_media_response_state import (
    ItemMediaResponseState,
    check_item_media_response_state,
)
from ..types import UNSET, Unset

if TYPE_CHECKING:
    from ..models.item_media_part_response import ItemMediaPartResponse
    from ..models.media_facts_response import MediaFactsResponse


T = TypeVar("T", bound="ItemMediaResponse")


@_attrs_define
class ItemMediaResponse:
    """One item's file and what is known about its contents.

    The file is the item's first; ``parts`` answers the same for each of them.

    ``state`` says whether looking again can change the answer: only a
    ``pending`` file is waiting for a reading. ``analysed`` carries ``media``,
    ``failed`` carries ``error``; ``skipped`` is a disc image or stream stub
    upstream never probes, ``missing`` a file not on disk, and ``off`` a file
    no reading is coming for while analysis is off or no ffprobe is found.

        Attributes:
            analysed (None | str):
            error (None | str):
            item (str):
            media (MediaFactsResponse | None):
            parts (list[ItemMediaPartResponse]):
            path (str):
            state (ItemMediaResponseState):
    """

    analysed: None | str
    error: None | str
    item: str
    media: MediaFactsResponse | None
    parts: list[ItemMediaPartResponse]
    path: str
    state: ItemMediaResponseState
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        from ..models.item_media_part_response import ItemMediaPartResponse  # noqa: PLC0415
        from ..models.media_facts_response import MediaFactsResponse  # noqa: PLC0415

        analysed: None | str
        analysed = self.analysed

        error: None | str
        error = self.error

        item = self.item

        media: dict[str, Any] | None
        if isinstance(self.media, MediaFactsResponse):
            media = self.media.to_dict()
        else:
            media = self.media

        parts = []
        for parts_item_data in self.parts:
            parts_item = parts_item_data.to_dict()
            parts.append(parts_item)

        path = self.path

        state: str = self.state

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "analysed": analysed,
                "error": error,
                "item": item,
                "media": media,
                "parts": parts,
                "path": path,
                "state": state,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.item_media_part_response import ItemMediaPartResponse  # noqa: PLC0415
        from ..models.media_facts_response import MediaFactsResponse  # noqa: PLC0415

        d = dict(src_dict)

        def _parse_analysed(data: object) -> None | str:
            if data is None:
                return data
            return cast(None | str, data)

        analysed = _parse_analysed(d.pop("analysed"))

        def _parse_error(data: object) -> None | str:
            if data is None:
                return data
            return cast(None | str, data)

        error = _parse_error(d.pop("error"))

        item = d.pop("item")

        def _parse_media(data: object) -> MediaFactsResponse | None:
            if data is None:
                return data
            try:
                if not isinstance(data, dict):
                    raise TypeError()
                media_type_0 = MediaFactsResponse.from_dict(data)

                return media_type_0
            except (TypeError, ValueError, AttributeError, KeyError):
                pass
            return cast(MediaFactsResponse | None, data)

        media = _parse_media(d.pop("media"))

        parts = []
        _parts = d.pop("parts")
        for parts_item_data in _parts:
            parts_item = ItemMediaPartResponse.from_dict(parts_item_data)

            parts.append(parts_item)

        path = d.pop("path")

        state = check_item_media_response_state(d.pop("state"))

        item_media_response = cls(
            analysed=analysed,
            error=error,
            item=item,
            media=media,
            parts=parts,
            path=path,
            state=state,
        )

        item_media_response.additional_properties = d
        return item_media_response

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

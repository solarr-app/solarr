from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

if TYPE_CHECKING:
    from ..models.blocklist_entry_response import BlocklistEntryResponse
    from ..models.search_operation_response import SearchOperationResponse


T = TypeVar("T", bound="BlockOutcomeResponse")


@_attrs_define
class BlockOutcomeResponse:
    """What blocking one acquisition's release did, step by step.

    ``error`` set means nothing was blocked and nothing else was tried.
    ``removal_error`` and ``search_error`` report the later steps on their own,
    because each is a separate external effect with its own recovery.

        Attributes:
            acquisition (str):
            blocked (bool):
            created (bool):
            deleted_data (bool):
            detached (str):
            entry (BlocklistEntryResponse | None):
            error (None | str):
            left_behind (str):
            removal_error (None | str):
            removed (bool):
            search_error (None | str):
            search_operation (None | SearchOperationResponse):
    """

    acquisition: str
    blocked: bool
    created: bool
    deleted_data: bool
    detached: str
    entry: BlocklistEntryResponse | None
    error: None | str
    left_behind: str
    removal_error: None | str
    removed: bool
    search_error: None | str
    search_operation: None | SearchOperationResponse
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        from ..models.blocklist_entry_response import BlocklistEntryResponse  # noqa: PLC0415
        from ..models.search_operation_response import SearchOperationResponse  # noqa: PLC0415

        acquisition = self.acquisition

        blocked = self.blocked

        created = self.created

        deleted_data = self.deleted_data

        detached = self.detached

        entry: dict[str, Any] | None
        if isinstance(self.entry, BlocklistEntryResponse):
            entry = self.entry.to_dict()
        else:
            entry = self.entry

        error: None | str
        error = self.error

        left_behind = self.left_behind

        removal_error: None | str
        removal_error = self.removal_error

        removed = self.removed

        search_error: None | str
        search_error = self.search_error

        search_operation: dict[str, Any] | None
        if isinstance(self.search_operation, SearchOperationResponse):
            search_operation = self.search_operation.to_dict()
        else:
            search_operation = self.search_operation

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "acquisition": acquisition,
                "blocked": blocked,
                "created": created,
                "deleted_data": deleted_data,
                "detached": detached,
                "entry": entry,
                "error": error,
                "left_behind": left_behind,
                "removal_error": removal_error,
                "removed": removed,
                "search_error": search_error,
                "search_operation": search_operation,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.blocklist_entry_response import BlocklistEntryResponse  # noqa: PLC0415
        from ..models.search_operation_response import SearchOperationResponse  # noqa: PLC0415

        d = dict(src_dict)
        acquisition = d.pop("acquisition")

        blocked = d.pop("blocked")

        created = d.pop("created")

        deleted_data = d.pop("deleted_data")

        detached = d.pop("detached")

        def _parse_entry(data: object) -> BlocklistEntryResponse | None:
            if data is None:
                return data
            try:
                if not isinstance(data, dict):
                    raise TypeError()
                entry_type_0 = BlocklistEntryResponse.from_dict(data)

                return entry_type_0
            except (TypeError, ValueError, AttributeError, KeyError):
                pass
            return cast(BlocklistEntryResponse | None, data)

        entry = _parse_entry(d.pop("entry"))

        def _parse_error(data: object) -> None | str:
            if data is None:
                return data
            return cast(None | str, data)

        error = _parse_error(d.pop("error"))

        left_behind = d.pop("left_behind")

        def _parse_removal_error(data: object) -> None | str:
            if data is None:
                return data
            return cast(None | str, data)

        removal_error = _parse_removal_error(d.pop("removal_error"))

        removed = d.pop("removed")

        def _parse_search_error(data: object) -> None | str:
            if data is None:
                return data
            return cast(None | str, data)

        search_error = _parse_search_error(d.pop("search_error"))

        def _parse_search_operation(data: object) -> None | SearchOperationResponse:
            if data is None:
                return data
            try:
                if not isinstance(data, dict):
                    raise TypeError()
                search_operation_type_0 = SearchOperationResponse.from_dict(data)

                return search_operation_type_0
            except (TypeError, ValueError, AttributeError, KeyError):
                pass
            return cast(None | SearchOperationResponse, data)

        search_operation = _parse_search_operation(d.pop("search_operation"))

        block_outcome_response = cls(
            acquisition=acquisition,
            blocked=blocked,
            created=created,
            deleted_data=deleted_data,
            detached=detached,
            entry=entry,
            error=error,
            left_behind=left_behind,
            removal_error=removal_error,
            removed=removed,
            search_error=search_error,
            search_operation=search_operation,
        )

        block_outcome_response.additional_properties = d
        return block_outcome_response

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

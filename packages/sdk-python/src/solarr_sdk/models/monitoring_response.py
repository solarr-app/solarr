from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

if TYPE_CHECKING:
    from ..models.item_row_response import ItemRowResponse
    from ..models.monitoring_action_response import MonitoringActionResponse
    from ..models.target_availability_response import TargetAvailabilityResponse
    from ..models.target_details_response import TargetDetailsResponse
    from ..models.target_metadata_response import TargetMetadataResponse
    from ..models.target_numbering_response import TargetNumberingResponse


T = TypeVar("T", bound="MonitoringResponse")


@_attrs_define
class MonitoringResponse:
    """The refreshed target plus the committed preset receipt, when one was applied.

    Attributes:
        aired (None | str):
        assigned_profile (None | str):
        availability (None | TargetAvailabilityResponse):
        details (None | TargetDetailsResponse):
        effective_profile (str):
        file_count (int):
        future_items (list[str] | None):
        item_count (int):
        items (list[ItemRowResponse]):
        key (str):
        kind (str):
        metadata (None | TargetMetadataResponse):
        missing_count (int):
        monitored (bool):
        numbering (None | TargetNumberingResponse):
        owner (str):
        poster (bool):
        release (None | str):
        sort_title (str):
        tag_ids (list[int]):
        target (str):
        title (str):
        year (int | None):
        monitoring (MonitoringActionResponse | None | Unset):
    """

    aired: None | str
    assigned_profile: None | str
    availability: None | TargetAvailabilityResponse
    details: None | TargetDetailsResponse
    effective_profile: str
    file_count: int
    future_items: list[str] | None
    item_count: int
    items: list[ItemRowResponse]
    key: str
    kind: str
    metadata: None | TargetMetadataResponse
    missing_count: int
    monitored: bool
    numbering: None | TargetNumberingResponse
    owner: str
    poster: bool
    release: None | str
    sort_title: str
    tag_ids: list[int]
    target: str
    title: str
    year: int | None
    monitoring: MonitoringActionResponse | None | Unset = UNSET
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        from ..models.item_row_response import ItemRowResponse  # noqa: PLC0415
        from ..models.monitoring_action_response import MonitoringActionResponse  # noqa: PLC0415
        from ..models.target_availability_response import TargetAvailabilityResponse  # noqa: PLC0415
        from ..models.target_details_response import TargetDetailsResponse  # noqa: PLC0415
        from ..models.target_metadata_response import TargetMetadataResponse  # noqa: PLC0415
        from ..models.target_numbering_response import TargetNumberingResponse  # noqa: PLC0415

        aired: None | str
        aired = self.aired

        assigned_profile: None | str
        assigned_profile = self.assigned_profile

        availability: dict[str, Any] | None
        if isinstance(self.availability, TargetAvailabilityResponse):
            availability = self.availability.to_dict()
        else:
            availability = self.availability

        details: dict[str, Any] | None
        if isinstance(self.details, TargetDetailsResponse):
            details = self.details.to_dict()
        else:
            details = self.details

        effective_profile = self.effective_profile

        file_count = self.file_count

        future_items: list[str] | None
        if isinstance(self.future_items, list):
            future_items = self.future_items

        else:
            future_items = self.future_items

        item_count = self.item_count

        items = []
        for items_item_data in self.items:
            items_item = items_item_data.to_dict()
            items.append(items_item)

        key = self.key

        kind = self.kind

        metadata: dict[str, Any] | None
        if isinstance(self.metadata, TargetMetadataResponse):
            metadata = self.metadata.to_dict()
        else:
            metadata = self.metadata

        missing_count = self.missing_count

        monitored = self.monitored

        numbering: dict[str, Any] | None
        if isinstance(self.numbering, TargetNumberingResponse):
            numbering = self.numbering.to_dict()
        else:
            numbering = self.numbering

        owner = self.owner

        poster = self.poster

        release: None | str
        release = self.release

        sort_title = self.sort_title

        tag_ids = self.tag_ids

        target = self.target

        title = self.title

        year: int | None
        year = self.year

        monitoring: dict[str, Any] | None | Unset
        if isinstance(self.monitoring, Unset):
            monitoring = UNSET
        elif isinstance(self.monitoring, MonitoringActionResponse):
            monitoring = self.monitoring.to_dict()
        else:
            monitoring = self.monitoring

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "aired": aired,
                "assigned_profile": assigned_profile,
                "availability": availability,
                "details": details,
                "effective_profile": effective_profile,
                "file_count": file_count,
                "future_items": future_items,
                "item_count": item_count,
                "items": items,
                "key": key,
                "kind": kind,
                "metadata": metadata,
                "missing_count": missing_count,
                "monitored": monitored,
                "numbering": numbering,
                "owner": owner,
                "poster": poster,
                "release": release,
                "sort_title": sort_title,
                "tag_ids": tag_ids,
                "target": target,
                "title": title,
                "year": year,
            }
        )
        if monitoring is not UNSET:
            field_dict["monitoring"] = monitoring

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.item_row_response import ItemRowResponse  # noqa: PLC0415
        from ..models.monitoring_action_response import MonitoringActionResponse  # noqa: PLC0415
        from ..models.target_availability_response import TargetAvailabilityResponse  # noqa: PLC0415
        from ..models.target_details_response import TargetDetailsResponse  # noqa: PLC0415
        from ..models.target_metadata_response import TargetMetadataResponse  # noqa: PLC0415
        from ..models.target_numbering_response import TargetNumberingResponse  # noqa: PLC0415

        d = dict(src_dict)

        def _parse_aired(data: object) -> None | str:
            if data is None:
                return data
            return cast(None | str, data)

        aired = _parse_aired(d.pop("aired"))

        def _parse_assigned_profile(data: object) -> None | str:
            if data is None:
                return data
            return cast(None | str, data)

        assigned_profile = _parse_assigned_profile(d.pop("assigned_profile"))

        def _parse_availability(data: object) -> None | TargetAvailabilityResponse:
            if data is None:
                return data
            try:
                if not isinstance(data, dict):
                    raise TypeError()
                availability_type_0 = TargetAvailabilityResponse.from_dict(data)

                return availability_type_0
            except (TypeError, ValueError, AttributeError, KeyError):
                pass
            return cast(None | TargetAvailabilityResponse, data)

        availability = _parse_availability(d.pop("availability"))

        def _parse_details(data: object) -> None | TargetDetailsResponse:
            if data is None:
                return data
            try:
                if not isinstance(data, dict):
                    raise TypeError()
                details_type_0 = TargetDetailsResponse.from_dict(data)

                return details_type_0
            except (TypeError, ValueError, AttributeError, KeyError):
                pass
            return cast(None | TargetDetailsResponse, data)

        details = _parse_details(d.pop("details"))

        effective_profile = d.pop("effective_profile")

        file_count = d.pop("file_count")

        def _parse_future_items(data: object) -> list[str] | None:
            if data is None:
                return data
            try:
                if not isinstance(data, list):
                    raise TypeError()
                future_items_type_0 = cast(list[str], data)

                return future_items_type_0
            except (TypeError, ValueError, AttributeError, KeyError):
                pass
            return cast(list[str] | None, data)

        future_items = _parse_future_items(d.pop("future_items"))

        item_count = d.pop("item_count")

        items = []
        _items = d.pop("items")
        for items_item_data in _items:
            items_item = ItemRowResponse.from_dict(items_item_data)

            items.append(items_item)

        key = d.pop("key")

        kind = d.pop("kind")

        def _parse_metadata(data: object) -> None | TargetMetadataResponse:
            if data is None:
                return data
            try:
                if not isinstance(data, dict):
                    raise TypeError()
                metadata_type_0 = TargetMetadataResponse.from_dict(data)

                return metadata_type_0
            except (TypeError, ValueError, AttributeError, KeyError):
                pass
            return cast(None | TargetMetadataResponse, data)

        metadata = _parse_metadata(d.pop("metadata"))

        missing_count = d.pop("missing_count")

        monitored = d.pop("monitored")

        def _parse_numbering(data: object) -> None | TargetNumberingResponse:
            if data is None:
                return data
            try:
                if not isinstance(data, dict):
                    raise TypeError()
                numbering_type_0 = TargetNumberingResponse.from_dict(data)

                return numbering_type_0
            except (TypeError, ValueError, AttributeError, KeyError):
                pass
            return cast(None | TargetNumberingResponse, data)

        numbering = _parse_numbering(d.pop("numbering"))

        owner = d.pop("owner")

        poster = d.pop("poster")

        def _parse_release(data: object) -> None | str:
            if data is None:
                return data
            return cast(None | str, data)

        release = _parse_release(d.pop("release"))

        sort_title = d.pop("sort_title")

        tag_ids = cast(list[int], d.pop("tag_ids"))

        target = d.pop("target")

        title = d.pop("title")

        def _parse_year(data: object) -> int | None:
            if data is None:
                return data
            return cast(int | None, data)

        year = _parse_year(d.pop("year"))

        def _parse_monitoring(data: object) -> MonitoringActionResponse | None | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            try:
                if not isinstance(data, dict):
                    raise TypeError()
                monitoring_type_0 = MonitoringActionResponse.from_dict(data)

                return monitoring_type_0
            except (TypeError, ValueError, AttributeError, KeyError):
                pass
            return cast(MonitoringActionResponse | None | Unset, data)

        monitoring = _parse_monitoring(d.pop("monitoring", UNSET))

        monitoring_response = cls(
            aired=aired,
            assigned_profile=assigned_profile,
            availability=availability,
            details=details,
            effective_profile=effective_profile,
            file_count=file_count,
            future_items=future_items,
            item_count=item_count,
            items=items,
            key=key,
            kind=kind,
            metadata=metadata,
            missing_count=missing_count,
            monitored=monitored,
            numbering=numbering,
            owner=owner,
            poster=poster,
            release=release,
            sort_title=sort_title,
            tag_ids=tag_ids,
            target=target,
            title=title,
            year=year,
            monitoring=monitoring,
        )

        monitoring_response.additional_properties = d
        return monitoring_response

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

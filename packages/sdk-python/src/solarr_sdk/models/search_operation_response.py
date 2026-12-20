from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..models.search_operation_response_outcome import (
    SearchOperationResponseOutcome,
    check_search_operation_response_outcome,
)
from ..models.search_operation_response_phase import (
    SearchOperationResponsePhase,
    check_search_operation_response_phase,
)
from ..types import UNSET, Unset

T = TypeVar("T", bound="SearchOperationResponse")


@_attrs_define
class SearchOperationResponse:
    """One search for one title's items.

    ``title`` and ``item_labels`` are the media module's names for the target
    and its items while the title is in the library; null and empty after.

        Attributes:
            acquisition (None | str):
            cancel_requested (bool):
            category (str):
            created (str):
            deadline (str):
            ended (None | str):
            id (str):
            item_labels (list[str]):
            item_summary (str):
            items (list[str]):
            key (str):
            late_acquisition (None | str):
            message (str):
            outcome (SearchOperationResponseOutcome):
            owner (str):
            phase (SearchOperationResponsePhase):
            reused (bool):
            started (None | str):
            state (str):
            target (str):
            title (None | str):
    """

    acquisition: None | str
    cancel_requested: bool
    category: str
    created: str
    deadline: str
    ended: None | str
    id: str
    item_labels: list[str]
    item_summary: str
    items: list[str]
    key: str
    late_acquisition: None | str
    message: str
    outcome: SearchOperationResponseOutcome
    owner: str
    phase: SearchOperationResponsePhase
    reused: bool
    started: None | str
    state: str
    target: str
    title: None | str
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        acquisition: None | str
        acquisition = self.acquisition

        cancel_requested = self.cancel_requested

        category = self.category

        created = self.created

        deadline = self.deadline

        ended: None | str
        ended = self.ended

        id = self.id

        item_labels = self.item_labels

        item_summary = self.item_summary

        items = self.items

        key = self.key

        late_acquisition: None | str
        late_acquisition = self.late_acquisition

        message = self.message

        outcome: str = self.outcome

        owner = self.owner

        phase: str = self.phase

        reused = self.reused

        started: None | str
        started = self.started

        state = self.state

        target = self.target

        title: None | str
        title = self.title

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "acquisition": acquisition,
                "cancel_requested": cancel_requested,
                "category": category,
                "created": created,
                "deadline": deadline,
                "ended": ended,
                "id": id,
                "item_labels": item_labels,
                "item_summary": item_summary,
                "items": items,
                "key": key,
                "late_acquisition": late_acquisition,
                "message": message,
                "outcome": outcome,
                "owner": owner,
                "phase": phase,
                "reused": reused,
                "started": started,
                "state": state,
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

        cancel_requested = d.pop("cancel_requested")

        category = d.pop("category")

        created = d.pop("created")

        deadline = d.pop("deadline")

        def _parse_ended(data: object) -> None | str:
            if data is None:
                return data
            return cast(None | str, data)

        ended = _parse_ended(d.pop("ended"))

        id = d.pop("id")

        item_labels = cast(list[str], d.pop("item_labels"))

        item_summary = d.pop("item_summary")

        items = cast(list[str], d.pop("items"))

        key = d.pop("key")

        def _parse_late_acquisition(data: object) -> None | str:
            if data is None:
                return data
            return cast(None | str, data)

        late_acquisition = _parse_late_acquisition(d.pop("late_acquisition"))

        message = d.pop("message")

        outcome = check_search_operation_response_outcome(d.pop("outcome"))

        owner = d.pop("owner")

        phase = check_search_operation_response_phase(d.pop("phase"))

        reused = d.pop("reused")

        def _parse_started(data: object) -> None | str:
            if data is None:
                return data
            return cast(None | str, data)

        started = _parse_started(d.pop("started"))

        state = d.pop("state")

        target = d.pop("target")

        def _parse_title(data: object) -> None | str:
            if data is None:
                return data
            return cast(None | str, data)

        title = _parse_title(d.pop("title"))

        search_operation_response = cls(
            acquisition=acquisition,
            cancel_requested=cancel_requested,
            category=category,
            created=created,
            deadline=deadline,
            ended=ended,
            id=id,
            item_labels=item_labels,
            item_summary=item_summary,
            items=items,
            key=key,
            late_acquisition=late_acquisition,
            message=message,
            outcome=outcome,
            owner=owner,
            phase=phase,
            reused=reused,
            started=started,
            state=state,
            target=target,
            title=title,
        )

        search_operation_response.additional_properties = d
        return search_operation_response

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

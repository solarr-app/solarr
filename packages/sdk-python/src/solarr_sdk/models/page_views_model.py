from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

if TYPE_CHECKING:
    from ..models.add_page_view_model import AddPageViewModel
    from ..models.blocklist_page_view_model import BlocklistPageViewModel
    from ..models.calendar_page_view_model import CalendarPageViewModel
    from ..models.cleanup_page_view_model import CleanupPageViewModel
    from ..models.history_page_view_model import HistoryPageViewModel
    from ..models.library_page_view_model import LibraryPageViewModel
    from ..models.queue_page_view_model import QueuePageViewModel
    from ..models.requests_page_view_model import RequestsPageViewModel
    from ..models.wanted_page_view_model import WantedPageViewModel


T = TypeVar("T", bound="PageViewsModel")


@_attrs_define
class PageViewsModel:
    """What each page reopens with (ADR-0068).

    Attributes:
        add (AddPageViewModel | None | Unset):
        blocklist (BlocklistPageViewModel | None | Unset):
        calendar (CalendarPageViewModel | None | Unset):
        cleanup (CleanupPageViewModel | None | Unset):
        history (HistoryPageViewModel | None | Unset):
        library (LibraryPageViewModel | None | Unset):
        queue (None | QueuePageViewModel | Unset):
        requests (None | RequestsPageViewModel | Unset):
        wanted (None | Unset | WantedPageViewModel):
    """

    add: AddPageViewModel | None | Unset = UNSET
    blocklist: BlocklistPageViewModel | None | Unset = UNSET
    calendar: CalendarPageViewModel | None | Unset = UNSET
    cleanup: CleanupPageViewModel | None | Unset = UNSET
    history: HistoryPageViewModel | None | Unset = UNSET
    library: LibraryPageViewModel | None | Unset = UNSET
    queue: None | QueuePageViewModel | Unset = UNSET
    requests: None | RequestsPageViewModel | Unset = UNSET
    wanted: None | Unset | WantedPageViewModel = UNSET

    def to_dict(self) -> dict[str, Any]:
        from ..models.add_page_view_model import AddPageViewModel  # noqa: PLC0415
        from ..models.blocklist_page_view_model import BlocklistPageViewModel  # noqa: PLC0415
        from ..models.calendar_page_view_model import CalendarPageViewModel  # noqa: PLC0415
        from ..models.cleanup_page_view_model import CleanupPageViewModel  # noqa: PLC0415
        from ..models.history_page_view_model import HistoryPageViewModel  # noqa: PLC0415
        from ..models.library_page_view_model import LibraryPageViewModel  # noqa: PLC0415
        from ..models.queue_page_view_model import QueuePageViewModel  # noqa: PLC0415
        from ..models.requests_page_view_model import RequestsPageViewModel  # noqa: PLC0415
        from ..models.wanted_page_view_model import WantedPageViewModel  # noqa: PLC0415

        add: dict[str, Any] | None | Unset
        if isinstance(self.add, Unset):
            add = UNSET
        elif isinstance(self.add, AddPageViewModel):
            add = self.add.to_dict()
        else:
            add = self.add

        blocklist: dict[str, Any] | None | Unset
        if isinstance(self.blocklist, Unset):
            blocklist = UNSET
        elif isinstance(self.blocklist, BlocklistPageViewModel):
            blocklist = self.blocklist.to_dict()
        else:
            blocklist = self.blocklist

        calendar: dict[str, Any] | None | Unset
        if isinstance(self.calendar, Unset):
            calendar = UNSET
        elif isinstance(self.calendar, CalendarPageViewModel):
            calendar = self.calendar.to_dict()
        else:
            calendar = self.calendar

        cleanup: dict[str, Any] | None | Unset
        if isinstance(self.cleanup, Unset):
            cleanup = UNSET
        elif isinstance(self.cleanup, CleanupPageViewModel):
            cleanup = self.cleanup.to_dict()
        else:
            cleanup = self.cleanup

        history: dict[str, Any] | None | Unset
        if isinstance(self.history, Unset):
            history = UNSET
        elif isinstance(self.history, HistoryPageViewModel):
            history = self.history.to_dict()
        else:
            history = self.history

        library: dict[str, Any] | None | Unset
        if isinstance(self.library, Unset):
            library = UNSET
        elif isinstance(self.library, LibraryPageViewModel):
            library = self.library.to_dict()
        else:
            library = self.library

        queue: dict[str, Any] | None | Unset
        if isinstance(self.queue, Unset):
            queue = UNSET
        elif isinstance(self.queue, QueuePageViewModel):
            queue = self.queue.to_dict()
        else:
            queue = self.queue

        requests: dict[str, Any] | None | Unset
        if isinstance(self.requests, Unset):
            requests = UNSET
        elif isinstance(self.requests, RequestsPageViewModel):
            requests = self.requests.to_dict()
        else:
            requests = self.requests

        wanted: dict[str, Any] | None | Unset
        if isinstance(self.wanted, Unset):
            wanted = UNSET
        elif isinstance(self.wanted, WantedPageViewModel):
            wanted = self.wanted.to_dict()
        else:
            wanted = self.wanted

        field_dict: dict[str, Any] = {}

        field_dict.update({})
        if add is not UNSET:
            field_dict["add"] = add
        if blocklist is not UNSET:
            field_dict["blocklist"] = blocklist
        if calendar is not UNSET:
            field_dict["calendar"] = calendar
        if cleanup is not UNSET:
            field_dict["cleanup"] = cleanup
        if history is not UNSET:
            field_dict["history"] = history
        if library is not UNSET:
            field_dict["library"] = library
        if queue is not UNSET:
            field_dict["queue"] = queue
        if requests is not UNSET:
            field_dict["requests"] = requests
        if wanted is not UNSET:
            field_dict["wanted"] = wanted

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.add_page_view_model import AddPageViewModel  # noqa: PLC0415
        from ..models.blocklist_page_view_model import BlocklistPageViewModel  # noqa: PLC0415
        from ..models.calendar_page_view_model import CalendarPageViewModel  # noqa: PLC0415
        from ..models.cleanup_page_view_model import CleanupPageViewModel  # noqa: PLC0415
        from ..models.history_page_view_model import HistoryPageViewModel  # noqa: PLC0415
        from ..models.library_page_view_model import LibraryPageViewModel  # noqa: PLC0415
        from ..models.queue_page_view_model import QueuePageViewModel  # noqa: PLC0415
        from ..models.requests_page_view_model import RequestsPageViewModel  # noqa: PLC0415
        from ..models.wanted_page_view_model import WantedPageViewModel  # noqa: PLC0415

        d = dict(src_dict)

        def _parse_add(data: object) -> AddPageViewModel | None | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            try:
                if not isinstance(data, dict):
                    raise TypeError()
                add_type_0 = AddPageViewModel.from_dict(data)

                return add_type_0
            except (TypeError, ValueError, AttributeError, KeyError):
                pass
            return cast(AddPageViewModel | None | Unset, data)

        add = _parse_add(d.pop("add", UNSET))

        def _parse_blocklist(data: object) -> BlocklistPageViewModel | None | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            try:
                if not isinstance(data, dict):
                    raise TypeError()
                blocklist_type_0 = BlocklistPageViewModel.from_dict(data)

                return blocklist_type_0
            except (TypeError, ValueError, AttributeError, KeyError):
                pass
            return cast(BlocklistPageViewModel | None | Unset, data)

        blocklist = _parse_blocklist(d.pop("blocklist", UNSET))

        def _parse_calendar(data: object) -> CalendarPageViewModel | None | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            try:
                if not isinstance(data, dict):
                    raise TypeError()
                calendar_type_0 = CalendarPageViewModel.from_dict(data)

                return calendar_type_0
            except (TypeError, ValueError, AttributeError, KeyError):
                pass
            return cast(CalendarPageViewModel | None | Unset, data)

        calendar = _parse_calendar(d.pop("calendar", UNSET))

        def _parse_cleanup(data: object) -> CleanupPageViewModel | None | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            try:
                if not isinstance(data, dict):
                    raise TypeError()
                cleanup_type_0 = CleanupPageViewModel.from_dict(data)

                return cleanup_type_0
            except (TypeError, ValueError, AttributeError, KeyError):
                pass
            return cast(CleanupPageViewModel | None | Unset, data)

        cleanup = _parse_cleanup(d.pop("cleanup", UNSET))

        def _parse_history(data: object) -> HistoryPageViewModel | None | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            try:
                if not isinstance(data, dict):
                    raise TypeError()
                history_type_0 = HistoryPageViewModel.from_dict(data)

                return history_type_0
            except (TypeError, ValueError, AttributeError, KeyError):
                pass
            return cast(HistoryPageViewModel | None | Unset, data)

        history = _parse_history(d.pop("history", UNSET))

        def _parse_library(data: object) -> LibraryPageViewModel | None | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            try:
                if not isinstance(data, dict):
                    raise TypeError()
                library_type_0 = LibraryPageViewModel.from_dict(data)

                return library_type_0
            except (TypeError, ValueError, AttributeError, KeyError):
                pass
            return cast(LibraryPageViewModel | None | Unset, data)

        library = _parse_library(d.pop("library", UNSET))

        def _parse_queue(data: object) -> None | QueuePageViewModel | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            try:
                if not isinstance(data, dict):
                    raise TypeError()
                queue_type_0 = QueuePageViewModel.from_dict(data)

                return queue_type_0
            except (TypeError, ValueError, AttributeError, KeyError):
                pass
            return cast(None | QueuePageViewModel | Unset, data)

        queue = _parse_queue(d.pop("queue", UNSET))

        def _parse_requests(data: object) -> None | RequestsPageViewModel | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            try:
                if not isinstance(data, dict):
                    raise TypeError()
                requests_type_0 = RequestsPageViewModel.from_dict(data)

                return requests_type_0
            except (TypeError, ValueError, AttributeError, KeyError):
                pass
            return cast(None | RequestsPageViewModel | Unset, data)

        requests = _parse_requests(d.pop("requests", UNSET))

        def _parse_wanted(data: object) -> None | Unset | WantedPageViewModel:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            try:
                if not isinstance(data, dict):
                    raise TypeError()
                wanted_type_0 = WantedPageViewModel.from_dict(data)

                return wanted_type_0
            except (TypeError, ValueError, AttributeError, KeyError):
                pass
            return cast(None | Unset | WantedPageViewModel, data)

        wanted = _parse_wanted(d.pop("wanted", UNSET))

        page_views_model = cls(
            add=add,
            blocklist=blocklist,
            calendar=calendar,
            cleanup=cleanup,
            history=history,
            library=library,
            queue=queue,
            requests=requests,
            wanted=wanted,
        )

        return page_views_model

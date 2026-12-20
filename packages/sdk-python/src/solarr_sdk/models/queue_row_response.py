from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

if TYPE_CHECKING:
    from ..models.acquisition_release_response import AcquisitionReleaseResponse
    from ..models.import_failure_response import ImportFailureResponse
    from ..models.rejected_release_response import RejectedReleaseResponse


T = TypeVar("T", bound="QueueRowResponse")


@_attrs_define
class QueueRowResponse:
    """An acquisition with its rejections.

    ``GET /api/v1/acquisitions`` lists acquisitions without them
    (``AcquisitionRowResponse``): about 150 rows each, they made the whole list
    an unbounded read.

        Attributes:
            download_client (None | str):
            files (list[str]):
            format_score (int):
            id (str):
            import_failures (list[ImportFailureResponse]):
            indexer (None | str):
            items (list[str]):
            key (str):
            matched_formats (list[str]):
            message (str):
            owner (str):
            profile (str):
            quality (None | str):
            query (str):
            rejections (list[RejectedReleaseResponse]):
            release (AcquisitionReleaseResponse | None):
            state (str):
            target (str):
            item_labels (list[str] | Unset):
            item_summary (str | Unset):  Default: ''.
            superseded_at (None | str | Unset):
            superseded_by (None | str | Unset):
            superseded_reason (None | str | Unset):
            title (None | str | Unset):
    """

    download_client: None | str
    files: list[str]
    format_score: int
    id: str
    import_failures: list[ImportFailureResponse]
    indexer: None | str
    items: list[str]
    key: str
    matched_formats: list[str]
    message: str
    owner: str
    profile: str
    quality: None | str
    query: str
    rejections: list[RejectedReleaseResponse]
    release: AcquisitionReleaseResponse | None
    state: str
    target: str
    item_labels: list[str] | Unset = UNSET
    item_summary: str | Unset = ""
    superseded_at: None | str | Unset = UNSET
    superseded_by: None | str | Unset = UNSET
    superseded_reason: None | str | Unset = UNSET
    title: None | str | Unset = UNSET
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        from ..models.acquisition_release_response import AcquisitionReleaseResponse  # noqa: PLC0415
        from ..models.import_failure_response import ImportFailureResponse  # noqa: PLC0415
        from ..models.rejected_release_response import RejectedReleaseResponse  # noqa: PLC0415

        download_client: None | str
        download_client = self.download_client

        files = self.files

        format_score = self.format_score

        id = self.id

        import_failures = []
        for import_failures_item_data in self.import_failures:
            import_failures_item = import_failures_item_data.to_dict()
            import_failures.append(import_failures_item)

        indexer: None | str
        indexer = self.indexer

        items = self.items

        key = self.key

        matched_formats = self.matched_formats

        message = self.message

        owner = self.owner

        profile = self.profile

        quality: None | str
        quality = self.quality

        query = self.query

        rejections = []
        for rejections_item_data in self.rejections:
            rejections_item = rejections_item_data.to_dict()
            rejections.append(rejections_item)

        release: dict[str, Any] | None
        if isinstance(self.release, AcquisitionReleaseResponse):
            release = self.release.to_dict()
        else:
            release = self.release

        state = self.state

        target = self.target

        item_labels: list[str] | Unset = UNSET
        if not isinstance(self.item_labels, Unset):
            item_labels = self.item_labels

        item_summary = self.item_summary

        superseded_at: None | str | Unset
        if isinstance(self.superseded_at, Unset):
            superseded_at = UNSET
        else:
            superseded_at = self.superseded_at

        superseded_by: None | str | Unset
        if isinstance(self.superseded_by, Unset):
            superseded_by = UNSET
        else:
            superseded_by = self.superseded_by

        superseded_reason: None | str | Unset
        if isinstance(self.superseded_reason, Unset):
            superseded_reason = UNSET
        else:
            superseded_reason = self.superseded_reason

        title: None | str | Unset
        if isinstance(self.title, Unset):
            title = UNSET
        else:
            title = self.title

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "download_client": download_client,
                "files": files,
                "format_score": format_score,
                "id": id,
                "import_failures": import_failures,
                "indexer": indexer,
                "items": items,
                "key": key,
                "matched_formats": matched_formats,
                "message": message,
                "owner": owner,
                "profile": profile,
                "quality": quality,
                "query": query,
                "rejections": rejections,
                "release": release,
                "state": state,
                "target": target,
            }
        )
        if item_labels is not UNSET:
            field_dict["item_labels"] = item_labels
        if item_summary is not UNSET:
            field_dict["item_summary"] = item_summary
        if superseded_at is not UNSET:
            field_dict["superseded_at"] = superseded_at
        if superseded_by is not UNSET:
            field_dict["superseded_by"] = superseded_by
        if superseded_reason is not UNSET:
            field_dict["superseded_reason"] = superseded_reason
        if title is not UNSET:
            field_dict["title"] = title

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.acquisition_release_response import AcquisitionReleaseResponse  # noqa: PLC0415
        from ..models.import_failure_response import ImportFailureResponse  # noqa: PLC0415
        from ..models.rejected_release_response import RejectedReleaseResponse  # noqa: PLC0415

        d = dict(src_dict)

        def _parse_download_client(data: object) -> None | str:
            if data is None:
                return data
            return cast(None | str, data)

        download_client = _parse_download_client(d.pop("download_client"))

        files = cast(list[str], d.pop("files"))

        format_score = d.pop("format_score")

        id = d.pop("id")

        import_failures = []
        _import_failures = d.pop("import_failures")
        for import_failures_item_data in _import_failures:
            import_failures_item = ImportFailureResponse.from_dict(
                import_failures_item_data
            )

            import_failures.append(import_failures_item)

        def _parse_indexer(data: object) -> None | str:
            if data is None:
                return data
            return cast(None | str, data)

        indexer = _parse_indexer(d.pop("indexer"))

        items = cast(list[str], d.pop("items"))

        key = d.pop("key")

        matched_formats = cast(list[str], d.pop("matched_formats"))

        message = d.pop("message")

        owner = d.pop("owner")

        profile = d.pop("profile")

        def _parse_quality(data: object) -> None | str:
            if data is None:
                return data
            return cast(None | str, data)

        quality = _parse_quality(d.pop("quality"))

        query = d.pop("query")

        rejections = []
        _rejections = d.pop("rejections")
        for rejections_item_data in _rejections:
            rejections_item = RejectedReleaseResponse.from_dict(rejections_item_data)

            rejections.append(rejections_item)

        def _parse_release(data: object) -> AcquisitionReleaseResponse | None:
            if data is None:
                return data
            try:
                if not isinstance(data, dict):
                    raise TypeError()
                release_type_0 = AcquisitionReleaseResponse.from_dict(data)

                return release_type_0
            except (TypeError, ValueError, AttributeError, KeyError):
                pass
            return cast(AcquisitionReleaseResponse | None, data)

        release = _parse_release(d.pop("release"))

        state = d.pop("state")

        target = d.pop("target")

        item_labels = cast(list[str], d.pop("item_labels", UNSET))

        item_summary = d.pop("item_summary", UNSET)

        def _parse_superseded_at(data: object) -> None | str | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(None | str | Unset, data)

        superseded_at = _parse_superseded_at(d.pop("superseded_at", UNSET))

        def _parse_superseded_by(data: object) -> None | str | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(None | str | Unset, data)

        superseded_by = _parse_superseded_by(d.pop("superseded_by", UNSET))

        def _parse_superseded_reason(data: object) -> None | str | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(None | str | Unset, data)

        superseded_reason = _parse_superseded_reason(d.pop("superseded_reason", UNSET))

        def _parse_title(data: object) -> None | str | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(None | str | Unset, data)

        title = _parse_title(d.pop("title", UNSET))

        queue_row_response = cls(
            download_client=download_client,
            files=files,
            format_score=format_score,
            id=id,
            import_failures=import_failures,
            indexer=indexer,
            items=items,
            key=key,
            matched_formats=matched_formats,
            message=message,
            owner=owner,
            profile=profile,
            quality=quality,
            query=query,
            rejections=rejections,
            release=release,
            state=state,
            target=target,
            item_labels=item_labels,
            item_summary=item_summary,
            superseded_at=superseded_at,
            superseded_by=superseded_by,
            superseded_reason=superseded_reason,
            title=title,
        )

        queue_row_response.additional_properties = d
        return queue_row_response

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

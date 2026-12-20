from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

if TYPE_CHECKING:
    from ..models.manual_import_result_response import ManualImportResultResponse


T = TypeVar("T", bound="ManualImportRunResponse")


@_attrs_define
class ManualImportRunResponse:
    """
    Attributes:
        already_imported (int):
        failed (int):
        imported (int):
        results (list[ManualImportResultResponse]):
    """

    already_imported: int
    failed: int
    imported: int
    results: list[ManualImportResultResponse]
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        from ..models.manual_import_result_response import ManualImportResultResponse  # noqa: PLC0415

        already_imported = self.already_imported

        failed = self.failed

        imported = self.imported

        results = []
        for results_item_data in self.results:
            results_item = results_item_data.to_dict()
            results.append(results_item)

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "already_imported": already_imported,
                "failed": failed,
                "imported": imported,
                "results": results,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.manual_import_result_response import ManualImportResultResponse  # noqa: PLC0415

        d = dict(src_dict)
        already_imported = d.pop("already_imported")

        failed = d.pop("failed")

        imported = d.pop("imported")

        results = []
        _results = d.pop("results")
        for results_item_data in _results:
            results_item = ManualImportResultResponse.from_dict(results_item_data)

            results.append(results_item)

        manual_import_run_response = cls(
            already_imported=already_imported,
            failed=failed,
            imported=imported,
            results=results,
        )

        manual_import_run_response.additional_properties = d
        return manual_import_run_response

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

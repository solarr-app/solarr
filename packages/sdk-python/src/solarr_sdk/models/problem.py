from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

if TYPE_CHECKING:
    from ..models.coded_problem_detail import CodedProblemDetail


T = TypeVar("T", bound="Problem")


@_attrs_define
class Problem:
    """Why the host refused a request.

    Attributes:
        detail (CodedProblemDetail | str):
    """

    detail: CodedProblemDetail | str
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        from ..models.coded_problem_detail import CodedProblemDetail  # noqa: PLC0415

        detail: dict[str, Any] | str
        if isinstance(self.detail, CodedProblemDetail):
            detail = self.detail.to_dict()
        else:
            detail = self.detail

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "detail": detail,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.coded_problem_detail import CodedProblemDetail  # noqa: PLC0415

        d = dict(src_dict)

        def _parse_detail(data: object) -> CodedProblemDetail | str:
            try:
                if not isinstance(data, dict):
                    raise TypeError()
                detail_type_1 = CodedProblemDetail.from_dict(data)

                return detail_type_1
            except (TypeError, ValueError, AttributeError, KeyError):
                pass
            return cast(CodedProblemDetail | str, data)

        detail = _parse_detail(d.pop("detail"))

        problem = cls(
            detail=detail,
        )

        problem.additional_properties = d
        return problem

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

from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

if TYPE_CHECKING:
    from ..models.add_page_view_model_kinds_type_0 import AddPageViewModelKindsType0


T = TypeVar("T", bound="AddPageViewModel")


@_attrs_define
class AddPageViewModel:
    """
    Attributes:
        kinds (AddPageViewModelKindsType0 | None | Unset):
    """

    kinds: AddPageViewModelKindsType0 | None | Unset = UNSET

    def to_dict(self) -> dict[str, Any]:
        from ..models.add_page_view_model_kinds_type_0 import AddPageViewModelKindsType0  # noqa: PLC0415

        kinds: dict[str, Any] | None | Unset
        if isinstance(self.kinds, Unset):
            kinds = UNSET
        elif isinstance(self.kinds, AddPageViewModelKindsType0):
            kinds = self.kinds.to_dict()
        else:
            kinds = self.kinds

        field_dict: dict[str, Any] = {}

        field_dict.update({})
        if kinds is not UNSET:
            field_dict["kinds"] = kinds

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.add_page_view_model_kinds_type_0 import AddPageViewModelKindsType0  # noqa: PLC0415

        d = dict(src_dict)

        def _parse_kinds(data: object) -> AddPageViewModelKindsType0 | None | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            try:
                if not isinstance(data, dict):
                    raise TypeError()
                kinds_type_0 = AddPageViewModelKindsType0.from_dict(data)

                return kinds_type_0
            except (TypeError, ValueError, AttributeError, KeyError):
                pass
            return cast(AddPageViewModelKindsType0 | None | Unset, data)

        kinds = _parse_kinds(d.pop("kinds", UNSET))

        add_page_view_model = cls(
            kinds=kinds,
        )

        return add_page_view_model

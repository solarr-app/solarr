from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..models.table_view_options_columns_type_0_item import (
    TableViewOptionsColumnsType0Item,
    check_table_view_options_columns_type_0_item,
)
from ..types import UNSET, Unset

T = TypeVar("T", bound="TableViewOptions")


@_attrs_define
class TableViewOptions:
    """
    Attributes:
        columns (list[TableViewOptionsColumnsType0Item] | None | Unset):
    """

    columns: list[TableViewOptionsColumnsType0Item] | None | Unset = UNSET

    def to_dict(self) -> dict[str, Any]:
        columns: list[str] | None | Unset
        if isinstance(self.columns, Unset):
            columns = UNSET
        elif isinstance(self.columns, list):
            columns = []
            for columns_type_0_item_data in self.columns:
                columns_type_0_item: str = columns_type_0_item_data
                columns.append(columns_type_0_item)

        else:
            columns = self.columns

        field_dict: dict[str, Any] = {}

        field_dict.update({})
        if columns is not UNSET:
            field_dict["columns"] = columns

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)

        def _parse_columns(
            data: object,
        ) -> list[TableViewOptionsColumnsType0Item] | None | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            try:
                if not isinstance(data, list):
                    raise TypeError()
                columns_type_0 = []
                _columns_type_0 = data
                for columns_type_0_item_data in _columns_type_0:
                    columns_type_0_item = check_table_view_options_columns_type_0_item(
                        columns_type_0_item_data
                    )

                    columns_type_0.append(columns_type_0_item)

                return columns_type_0
            except (TypeError, ValueError, AttributeError, KeyError):
                pass
            return cast(list[TableViewOptionsColumnsType0Item] | None | Unset, data)

        columns = _parse_columns(d.pop("columns", UNSET))

        table_view_options = cls(
            columns=columns,
        )

        return table_view_options

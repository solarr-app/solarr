from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

if TYPE_CHECKING:
    from ..models.format_import_body_documents_item import FormatImportBodyDocumentsItem


T = TypeVar("T", bound="FormatImportBody")


@_attrs_define
class FormatImportBody:
    """Upstream custom-format documents to translate into stored formats.

    ``surface`` is required and never guessed. The two applications number
    their sources differently, so the same document read against the wrong one
    yields a format that tests the wrong thing — a failure nothing downstream
    can detect, which is exactly the kind this host refuses to risk on a
    default.

    ``documents`` is declared as open objects on purpose. What they carry is
    upstream's own resource shape, key for key, and naming those keys in this
    module would move upstream's vocabulary into core. The translation and the
    keys both live behind the compatibility boundary; what comes back is a
    typed native report.

    ``replace`` decides what an existing key means. Left alone, a document
    whose name is already stored is refused and said so, because overwriting a
    format someone has since edited by hand is not what "import a guide"
    usually means. Set, it overwrites deliberately.

        Attributes:
            documents (list[FormatImportBodyDocumentsItem]):
            surface (str):
            media_kinds (list[str] | Unset):
            replace (bool | Unset):  Default: False.
    """

    documents: list[FormatImportBodyDocumentsItem]
    surface: str
    media_kinds: list[str] | Unset = UNSET
    replace: bool | Unset = False
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        from ..models.format_import_body_documents_item import (
            FormatImportBodyDocumentsItem,  # noqa: PLC0415
        )

        documents = []
        for documents_item_data in self.documents:
            documents_item = documents_item_data.to_dict()
            documents.append(documents_item)

        surface = self.surface

        media_kinds: list[str] | Unset = UNSET
        if not isinstance(self.media_kinds, Unset):
            media_kinds = self.media_kinds

        replace = self.replace

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "documents": documents,
                "surface": surface,
            }
        )
        if media_kinds is not UNSET:
            field_dict["media_kinds"] = media_kinds
        if replace is not UNSET:
            field_dict["replace"] = replace

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.format_import_body_documents_item import (
            FormatImportBodyDocumentsItem,  # noqa: PLC0415
        )

        d = dict(src_dict)
        documents = []
        _documents = d.pop("documents")
        for documents_item_data in _documents:
            documents_item = FormatImportBodyDocumentsItem.from_dict(
                documents_item_data
            )

            documents.append(documents_item)

        surface = d.pop("surface")

        media_kinds = cast(list[str], d.pop("media_kinds", UNSET))

        replace = d.pop("replace", UNSET)

        format_import_body = cls(
            documents=documents,
            surface=surface,
            media_kinds=media_kinds,
            replace=replace,
        )

        format_import_body.additional_properties = d
        return format_import_body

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

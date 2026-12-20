from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

if TYPE_CHECKING:
    from ..models.revision_response import RevisionResponse


T = TypeVar("T", bound="ParsedQualityResponse")


@_attrs_define
class ParsedQualityResponse:
    """One release's quality as the parser read it, with how it read it.

    ``source_detection`` and ``resolution_detection`` say where each half came
    from — the name itself, or a fallback the parser applied. A person asking
    why a release was graded the way it was is asking that question, and a
    document that carried only the verdict could not answer it.

        Attributes:
            modifier (str):
            resolution (int):
            resolution_detection (str):
            revision (RevisionResponse): PROPER/REPACK/REAL standing of one file or release.
            source (str):
            source_detection (str):
    """

    modifier: str
    resolution: int
    resolution_detection: str
    revision: RevisionResponse
    source: str
    source_detection: str
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        from ..models.revision_response import RevisionResponse  # noqa: PLC0415

        modifier = self.modifier

        resolution = self.resolution

        resolution_detection = self.resolution_detection

        revision = self.revision.to_dict()

        source = self.source

        source_detection = self.source_detection

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "modifier": modifier,
                "resolution": resolution,
                "resolution_detection": resolution_detection,
                "revision": revision,
                "source": source,
                "source_detection": source_detection,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.revision_response import RevisionResponse  # noqa: PLC0415

        d = dict(src_dict)
        modifier = d.pop("modifier")

        resolution = d.pop("resolution")

        resolution_detection = d.pop("resolution_detection")

        revision = RevisionResponse.from_dict(d.pop("revision"))

        source = d.pop("source")

        source_detection = d.pop("source_detection")

        parsed_quality_response = cls(
            modifier=modifier,
            resolution=resolution,
            resolution_detection=resolution_detection,
            revision=revision,
            source=source,
            source_detection=source_detection,
        )

        parsed_quality_response.additional_properties = d
        return parsed_quality_response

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

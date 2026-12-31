from __future__ import annotations

import datetime
from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

if TYPE_CHECKING:
    from ..models.external_link_response import ExternalLinkResponse
    from ..models.requestable_person_credit_response import (
        RequestablePersonCreditResponse,
    )


T = TypeVar("T", bound="RequestablePersonResponse")


@_attrs_define
class RequestablePersonResponse:
    """
    Attributes:
        biography (str):
        birthday (datetime.date | None):
        credits_ (list[RequestablePersonCreditResponse]):
        deathday (datetime.date | None):
        external_links (list[ExternalLinkResponse]):
        has_image (bool):
        known_for (str):
        name (str):
        namespace (str):
        place_of_birth (str):
        value (str):
    """

    biography: str
    birthday: datetime.date | None
    credits_: list[RequestablePersonCreditResponse]
    deathday: datetime.date | None
    external_links: list[ExternalLinkResponse]
    has_image: bool
    known_for: str
    name: str
    namespace: str
    place_of_birth: str
    value: str
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        from ..models.external_link_response import ExternalLinkResponse  # noqa: PLC0415
        from ..models.requestable_person_credit_response import (
            RequestablePersonCreditResponse,  # noqa: PLC0415
        )

        biography = self.biography

        birthday: None | str
        if isinstance(self.birthday, datetime.date):
            birthday = self.birthday.isoformat()
        else:
            birthday = self.birthday

        credits_ = []
        for credits_item_data in self.credits_:
            credits_item = credits_item_data.to_dict()
            credits_.append(credits_item)

        deathday: None | str
        if isinstance(self.deathday, datetime.date):
            deathday = self.deathday.isoformat()
        else:
            deathday = self.deathday

        external_links = []
        for external_links_item_data in self.external_links:
            external_links_item = external_links_item_data.to_dict()
            external_links.append(external_links_item)

        has_image = self.has_image

        known_for = self.known_for

        name = self.name

        namespace = self.namespace

        place_of_birth = self.place_of_birth

        value = self.value

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "biography": biography,
                "birthday": birthday,
                "credits": credits_,
                "deathday": deathday,
                "external_links": external_links,
                "has_image": has_image,
                "known_for": known_for,
                "name": name,
                "namespace": namespace,
                "place_of_birth": place_of_birth,
                "value": value,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.external_link_response import ExternalLinkResponse  # noqa: PLC0415
        from ..models.requestable_person_credit_response import (
            RequestablePersonCreditResponse,  # noqa: PLC0415
        )

        d = dict(src_dict)
        biography = d.pop("biography")

        def _parse_birthday(data: object) -> datetime.date | None:
            if data is None:
                return data
            try:
                if not isinstance(data, str):
                    raise TypeError()
                birthday_type_0 = datetime.date.fromisoformat(data)

                return birthday_type_0
            except (TypeError, ValueError, AttributeError, KeyError):
                pass
            return cast(datetime.date | None, data)

        birthday = _parse_birthday(d.pop("birthday"))

        credits_ = []
        _credits_ = d.pop("credits")
        for credits_item_data in _credits_:
            credits_item = RequestablePersonCreditResponse.from_dict(credits_item_data)

            credits_.append(credits_item)

        def _parse_deathday(data: object) -> datetime.date | None:
            if data is None:
                return data
            try:
                if not isinstance(data, str):
                    raise TypeError()
                deathday_type_0 = datetime.date.fromisoformat(data)

                return deathday_type_0
            except (TypeError, ValueError, AttributeError, KeyError):
                pass
            return cast(datetime.date | None, data)

        deathday = _parse_deathday(d.pop("deathday"))

        external_links = []
        _external_links = d.pop("external_links")
        for external_links_item_data in _external_links:
            external_links_item = ExternalLinkResponse.from_dict(
                external_links_item_data
            )

            external_links.append(external_links_item)

        has_image = d.pop("has_image")

        known_for = d.pop("known_for")

        name = d.pop("name")

        namespace = d.pop("namespace")

        place_of_birth = d.pop("place_of_birth")

        value = d.pop("value")

        requestable_person_response = cls(
            biography=biography,
            birthday=birthday,
            credits_=credits_,
            deathday=deathday,
            external_links=external_links,
            has_image=has_image,
            known_for=known_for,
            name=name,
            namespace=namespace,
            place_of_birth=place_of_birth,
            value=value,
        )

        requestable_person_response.additional_properties = d
        return requestable_person_response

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

from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

T = TypeVar("T", bound="SessionBody")


@_attrs_define
class SessionBody:
    """Sign in with an account's username and password.

    Nothing else is accepted: the browser never signs in with the API key
    (ADR-0054), and a host with no account needs no sign-in to create its
    first administrator (ADR-0066).

        Attributes:
            password (None | str | Unset):
            server_key (None | str | Unset):
            username (None | str | Unset):
    """

    password: None | str | Unset = UNSET
    server_key: None | str | Unset = UNSET
    username: None | str | Unset = UNSET

    def to_dict(self) -> dict[str, Any]:
        password: None | str | Unset
        if isinstance(self.password, Unset):
            password = UNSET
        else:
            password = self.password

        server_key: None | str | Unset
        if isinstance(self.server_key, Unset):
            server_key = UNSET
        else:
            server_key = self.server_key

        username: None | str | Unset
        if isinstance(self.username, Unset):
            username = UNSET
        else:
            username = self.username

        field_dict: dict[str, Any] = {}

        field_dict.update({})
        if password is not UNSET:
            field_dict["password"] = password
        if server_key is not UNSET:
            field_dict["server_key"] = server_key
        if username is not UNSET:
            field_dict["username"] = username

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)

        def _parse_password(data: object) -> None | str | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(None | str | Unset, data)

        password = _parse_password(d.pop("password", UNSET))

        def _parse_server_key(data: object) -> None | str | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(None | str | Unset, data)

        server_key = _parse_server_key(d.pop("server_key", UNSET))

        def _parse_username(data: object) -> None | str | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(None | str | Unset, data)

        username = _parse_username(d.pop("username", UNSET))

        session_body = cls(
            password=password,
            server_key=server_key,
            username=username,
        )

        return session_body

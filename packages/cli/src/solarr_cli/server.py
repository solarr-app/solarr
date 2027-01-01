"""Every command that is a request to a running host, over the SDK's request bodies.

Answers stay plain JSON: commands print the host's answer unchanged, and a model would
drop what it does not know or refuse a value a newer host has added.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import unicodedata
from http.client import HTTPException
from typing import cast
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen

from solarr_sdk.models import (
    AcquisitionBody,
    BulkUserRequestsBody,
    DefaultAllowanceBody,
    DefaultAllowancesBody,
    ExternalSignInSettingsBody,
    ImportUsersBody,
    InstanceBody,
    InstanceBodyConfiguration,
    InstanceTestBody,
    InstanceTestBodyConfiguration,
    InstanceUpdateBody,
    InstanceUpdateBodyConfiguration,
    LinkUserBody,
    ProfileAssignmentBody,
    RequestAllowanceBody,
    RequestDefaultsBody,
    ResolveBody,
    RootFolderBody,
    RootFolderNameBody,
    UnlinkUserBody,
    UserBody,
    UserUpdateBody,
)
from solarr_sdk.models.import_users_body_role_type_0 import check_import_users_body_role_type_0
from solarr_sdk.models.user_body_role import check_user_body_role
from solarr_sdk.models.user_update_body_role_type_0 import check_user_update_body_role_type_0
from solarr_sdk.types import UNSET, Unset

from solarr_cli.arguments import (
    allowances,
    argument,
    optional_string,
    read_password,
    required_string,
    split_target,
    strings,
)
from solarr_cli.bodies import format_body, movie_body, profile_body, series_body
from solarr_cli.commands import (
    INSTANCE_COLLECTIONS,
    PLUGIN_WAIT_SECONDS,
    HttpCommand,
    command_for,
    failed_entries,
    failed_entry,
    read_json,
    request_for,
)
from solarr_cli.errors import CliUsageError, NoAnswer
from solarr_cli.output import Column, Columns, as_text, print_result

# What an acquisition watch stops at; a grabbed entry is still on its way.
_SETTLED_STATES = ("imported", "failed")
# What a reverse proxy answers while the host behind it is away.
_GATEWAY_STATUSES = (502, 503, 504)
_USERNAME_MAX_LENGTH = 64


class PlainText(bytes):
    """A route's answer that is printed as it came, because it is not JSON."""

    __slots__ = ()


def _username_key(username: str) -> str | None:
    """The key the host looks an account up by, or None for a name no account can have.

    The host's ``username_key``, stated here so that any spelling that signs in also
    matches; tests/test_cli_sync.py holds the two to the same answers.
    """

    if len(username) > 4 * _USERNAME_MAX_LENGTH:
        return None
    name = unicodedata.normalize("NFKC", username).strip()
    if not 1 <= len(name) <= _USERNAME_MAX_LENGTH:
        return None
    if any(unicodedata.category(character).startswith("C") for character in name):
        return None
    return name.casefold()


def http_json(
    server: str,
    api_key: str,
    method: str,
    path: str,
    body: object | None = None,
    *,
    timeout: float = 10,
) -> object:
    return cast(
        object, json.loads(http_bytes(server, api_key, method, path, body, timeout=timeout))
    )


def http_bytes(
    server: str,
    api_key: str,
    method: str,
    path: str,
    body: object | None = None,
    *,
    timeout: float = 10,
) -> bytes:
    data = json.dumps(body).encode() if body is not None else None
    request = Request(
        f"{server.rstrip('/')}{path}",
        data=data,
        method=method,
        headers={"Content-Type": "application/json", "X-Api-Key": api_key},
    )
    # Only a request that changes something leaves its outcome in doubt.
    doubt = "" if method == "GET" else "; the request may still take effect"
    try:
        with urlopen(request, timeout=timeout) as response:
            return cast(bytes, response.read())
    except TimeoutError:
        # Raised directly once the request is sent, so the host may have acted on it.
        raise NoAnswer(f"server did not answer within {timeout:g} seconds{doubt}") from None
    except HTTPError as error:
        try:
            payload: object = json.loads(error.read())
        except (json.JSONDecodeError, UnicodeDecodeError, OSError, HTTPException):
            raise _unexplained_status(error.code) from None
        if isinstance(payload, dict):
            detail = cast(dict[object, object], payload).get("detail")
            if isinstance(detail, str):
                raise CliUsageError(detail) from None
            # A coded refusal still carries the host's sentence.
            if isinstance(detail, dict):
                message = cast(dict[object, object], detail).get("message")
                if isinstance(message, str):
                    raise CliUsageError(message) from None
                # No sentence, only facts: a busy search names what holds the slot.
                raise CliUsageError(json.dumps(detail, sort_keys=True)) from None
            if isinstance(detail, list):
                raise CliUsageError(
                    _validation_sentence(cast(list[object], detail))
                    or f"server returned HTTP {error.code}"
                ) from None
        raise _unexplained_status(error.code) from None
    except URLError:
        raise NoAnswer("server is unavailable") from None
    except (OSError, HTTPException):
        # urllib wraps only the send, so this connection was lost after it.
        raise NoAnswer(f"server closed the connection before answering{doubt}") from None


def _unexplained_status(code: int) -> CliUsageError:
    """A failure with no sentence from the host; from a gateway, the host is out of its reach."""

    kind = NoAnswer if code in _GATEWAY_STATUSES else CliUsageError
    return kind(f"server returned HTTP {code}")


def _validation_sentence(errors: list[object]) -> str | None:
    """Which field the host refused and why, leaving out the value it echoes."""

    said: list[str] = []
    for entry in errors:
        if not isinstance(entry, dict):
            continue
        fields = cast(dict[str, object], entry)
        location = fields.get("loc")
        field = (
            cast(list[object], location)[-1]
            if isinstance(location, list) and location
            else "request"
        )
        said.append(f"{field}: {fields.get('msg')}")
    return "; ".join(said) or None


def _table_command(arguments: argparse.Namespace) -> HttpCommand | None:
    kind = argument(arguments, "kind")
    return command_for(kind, argument(arguments, "action")) if isinstance(kind, str) else None


def _allowed(value: object) -> str:
    """A requester's allowances on one line, such as ``movie 5, audiobook off``."""

    entries = cast(list[dict[str, object]], value)
    return ", ".join(
        f"{entry.get('kind')} "
        + ("off" if not entry.get("allowed") else str(entry.get("weekly_limit") or "unlimited"))
        for entry in entries
    )


def _not_in_use(user: dict[str, object]) -> str:
    """Allowances a former requester keeps are not what it may ask for now."""

    if user.get("role") != "requester":
        return "kept, not in use: "
    return "defaults: " if user.get("uses_default_requests") is True else ""


def _auth_label(value: object) -> str:
    return str(value) if value else "local"


def _auth_note(user: dict[str, object]) -> str:
    if user.get("auth_source") != "external":
        return ""
    server_name = user.get("auth_server_name")
    server_key = user.get("auth_server_key")
    if server_name and server_key:
        label = f"{server_name} ({server_key})"
    else:
        label = str(server_name or server_key or "external")
    if user.get("auth_server_available") is False:
        return f"{label} [unavailable]"
    return label


_USER_COLUMNS = Columns(
    (
        Column("ID", "id"),
        Column("USERNAME", "username"),
        Column("ROLE", "role"),
        Column("AUTH", "auth_source", _auth_label, note=_auth_note),
        Column("CREATED_AT", "created_at"),
        Column("UPDATED_AT", "updated_at"),
        Column("REQUESTS", "requests", _allowed, note=_not_in_use),
    )
)

_IMPORT_CANDIDATE_COLUMNS = Columns(
    (
        Column("ID", "id"),
        Column("USERNAME", "username"),
        Column("STATUS", "status"),
        Column("LINKED_USER", "linked_username"),
    )
)


def _new_requester(value: object) -> str:
    entry = cast(dict[str, object], value)
    return str(entry.get("weekly_limit") or "unlimited") if entry.get("allowed") else "off"


_DEFAULTS_COLUMNS = Columns(
    (
        Column("KIND", "kind"),
        Column("VARIANT", "variant"),
        Column("ROOT_FOLDER_KEY", "root_folder_key"),
        Column("PROFILE_KEY", "profile_key"),
        Column("SET_UP", "set_up"),
        Column("NEW_REQUESTER", "new_requester", _new_requester),
    )
)


def _defaults_rows(listed: list[dict[str, object]]) -> list[dict[str, object]]:
    """Each media kind, and below it a row for each of its variants."""

    rows: list[dict[str, object]] = []
    for entry in listed:
        rows.append(entry)
        for one in cast(list[dict[str, object]], entry.get("variants")):
            own = f"same as {entry.get('kind')}"
            rows.append(
                {
                    "kind": entry.get("kind"),
                    "variant": one.get("variant"),
                    "root_folder_key": one.get("root_folder_key") or own,
                    "profile_key": one.get("profile_key") or own,
                }
            )
    return rows


def command_text(arguments: argparse.Namespace, result: object) -> str:
    """The answer as ``--output text`` prints it."""

    if (argument(arguments, "kind"), argument(arguments, "action")) == ("request", "defaults"):
        rows = _defaults_rows(cast(list[dict[str, object]], result))
        return as_text(rows, _DEFAULTS_COLUMNS)
    return as_text(result, command_columns(arguments))


def command_columns(arguments: argparse.Namespace) -> Columns | None:
    """The columns chosen for this command's list, when it has any."""

    pair = (argument(arguments, "kind"), argument(arguments, "action"))
    if pair == ("user", "list"):
        return _USER_COLUMNS
    if pair == ("user", "import-list"):
        return _IMPORT_CANDIDATE_COLUMNS
    command = _table_command(arguments)
    return None if command is None else command.columns


def command_failure(arguments: argparse.Namespace, result: object) -> str | None:
    """Why a successful answer still means the command failed, so a script's ``&&`` stops."""

    kind = argument(arguments, "kind")
    action = argument(arguments, "action")
    if (kind, action) in (("acquisition", "start"), ("acquisition", "watch")):
        return failed_entry(result)
    if kind == "upgrade":
        return failed_entries(result)
    if kind in INSTANCE_COLLECTIONS and action == "test" and isinstance(result, dict):
        answer = cast(dict[str, object], result)
        return None if answer.get("ok") else str(answer.get("message"))
    command = _table_command(arguments)
    return None if command is None or command.failure is None else command.failure(result)


def _category(arguments: argparse.Namespace) -> str:
    """The download category, which is legitimately empty by default."""

    value = argument(arguments, "category")
    if value is None:
        return ""
    if not isinstance(value, str):
        raise TypeError("category must be text")
    return value


def _scope(arguments: argparse.Namespace) -> str:
    """The ``?target=`` query for the commands that take an optional scope."""

    target = optional_string(arguments, "target")
    return f"?target={quote(target)}" if target else ""


def _acquisition_over_http(
    arguments: argparse.Namespace, server: str, api_key: str, action: str, key: str | None
) -> object:
    if action == "start":
        body = AcquisitionBody(
            target=required_string(arguments, "target"),
            items=list(strings(arguments, "item")),
            category=_category(arguments),
        )
        return http_json(
            server,
            api_key,
            "POST",
            "/api/v1/acquisitions",
            body.to_dict(),
            timeout=PLUGIN_WAIT_SECONDS,
        )
    if action == "list":
        return http_json(server, api_key, "GET", "/api/v1/acquisitions")
    if action == "watch":
        if key is None:
            raise ValueError("key is required")
        return _watch_acquisition(arguments, server, api_key, key)
    if action == "history":
        # No id asks for every acquisition's history, which is a different
        # endpoint rather than a filter over one acquisition's.
        path = (
            f"/api/v1/acquisitions/{quote(key, safe='')}/history"
            if key
            else "/api/v1/acquisition-history"
        )
        return http_json(server, api_key, "GET", path)
    if key is None:
        raise ValueError("key is required")
    if action == "import":
        return http_json(
            server,
            api_key,
            "POST",
            f"/api/v1/acquisitions/{quote(key, safe='')}/import",
            timeout=PLUGIN_WAIT_SECONDS,
        )
    return http_json(server, api_key, "GET", f"/api/v1/acquisitions/{quote(key, safe='')}")


def _watch_acquisition(
    arguments: argparse.Namespace, server: str, api_key: str, key: str
) -> object:
    """Read an entry until it settles, returning it for the caller to print and judge.

    Polled rather than read from the event stream: that says only which of a browser's
    caches went stale, and a reverse proxy may hold it back where it would not a read.

    A host that goes quiet after answering is restarting, and the entry carries on, so
    only the first read may end the watch that way: a wrong URL should not wait forever.
    A reverse proxy says so with a gateway status or a page of its own.
    """

    interval = cast(float, argument(arguments, "interval"))
    limit = cast("float | None", argument(arguments, "timeout"))
    deadline = None if limit is None else time.monotonic() + limit
    path = f"/api/v1/acquisitions/{quote(key, safe='')}"
    state: object = None
    reached = False
    quiet = False
    while True:
        try:
            entry = http_json(server, api_key, "GET", path)
        except (NoAnswer, json.JSONDecodeError, UnicodeDecodeError):
            if not reached:
                raise
            if not quiet:
                print("no answer from the host; still watching", file=sys.stderr, flush=True)
            quiet = True
        else:
            reached, quiet = True, False
            current = (
                cast(dict[str, object], entry).get("state") if isinstance(entry, dict) else None
            )
            # An answer with no state would never settle, and this would wait on it for good.
            if not isinstance(current, str):
                raise CliUsageError(f"the host's answer for {key} is not an acquisition")
            if current in _SETTLED_STATES:
                return entry
            if current != state:
                line = as_text({current: cast(dict[str, object], entry).get("message")})
                print_result(arguments, entry, lambda line=line: line, flush=True)
                state = current
        if deadline is None:
            time.sleep(interval)
            continue
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise CliUsageError(f"still {state} after {limit:g} seconds; it carries on on the host")
        time.sleep(min(interval, remaining))


def _instance_over_http(
    arguments: argparse.Namespace,
    server: str,
    api_key: str,
    kind: str,
    action: str,
    key: str | None,
) -> object:
    collection = INSTANCE_COLLECTIONS[kind]
    if action == "list":
        return http_json(server, api_key, "GET", f"/api/v1/{collection}")
    if key is None:
        raise ValueError("key is required")
    instance = f"/api/v1/{collection}/{quote(key, safe='')}"
    if action in ("add", "update", "test"):
        plugin_id = required_string(arguments, "plugin")
        configuration = _settings(arguments)
        keep = argument(arguments, "keep_secret")
        if action == "test":
            # A test names no key on the wire unless it reads a stored secret:
            # otherwise nothing is stored, so there is nothing for a key to identify.
            test = InstanceTestBody(
                plugin_id=plugin_id,
                config_schema_version=_config_version(arguments),
                configuration=InstanceTestBodyConfiguration.from_dict(configuration),
                instance_key=key if keep else UNSET,
                retain_secret_fields=cast(list[str], keep) if keep else UNSET,
            )
            return http_json(
                server,
                api_key,
                "POST",
                f"/api/v1/{collection}/test",
                test.to_dict(),
                timeout=PLUGIN_WAIT_SECONDS,
            )
        # The route replaces the whole instance, and what was not stated here stays as it is.
        stored: object = {}
        if action == "update":
            stored = http_json(server, api_key, "GET", instance, timeout=PLUGIN_WAIT_SECONDS)
        kept = cast(dict[str, object], stored) if isinstance(stored, dict) else {}
        enabled = kept.get("enabled", True)
        if argument(arguments, "disabled") is True:
            enabled = False
        elif argument(arguments, "enabled") is True:
            enabled = True
        name = cast(str, optional_string(arguments, "name") or kept.get("name") or key)
        # Nothing here states this one and the route would blank it: it names who synced this.
        provenance = cast("str | None | Unset", kept.get("provenance", UNSET))
        # Absent is the host's own default on add, and keeps what is stored on update.
        tags = cast("list[int] | None", argument(arguments, "tag_id"))
        events = cast("list[str] | None", argument(arguments, "event"))
        # Saving activates the plugin, which may contact its service.
        if action == "add":
            added = InstanceBody(
                key=key,
                name=name,
                plugin_id=plugin_id,
                config_schema_version=_config_version(arguments),
                configuration=InstanceBodyConfiguration.from_dict(configuration),
                enabled=cast(bool, enabled),
                provenance=provenance,
                tag_ids=UNSET if tags is None else tags,
                notification_events=UNSET if events is None else events,
            )
            return http_json(
                server,
                api_key,
                "POST",
                f"/api/v1/{collection}",
                added.to_dict(),
                timeout=PLUGIN_WAIT_SECONDS,
            )
        updated = InstanceUpdateBody(
            key=key,
            name=name,
            plugin_id=plugin_id,
            config_schema_version=_config_version(arguments),
            configuration=InstanceUpdateBodyConfiguration.from_dict(configuration),
            enabled=cast(bool, enabled),
            provenance=provenance,
            tag_ids=UNSET if tags is None else tags,
            notification_events=UNSET if events is None else events,
            retain_secret_fields=cast(list[str], keep) if keep else UNSET,
        )
        return http_json(
            server,
            api_key,
            "PUT",
            instance,
            updated.to_dict(),
            timeout=PLUGIN_WAIT_SECONDS,
        )
    method = "GET" if action == "show" else "DELETE"
    return http_json(server, api_key, method, instance)


def _config_version(arguments: argparse.Namespace) -> int:
    version = argument(arguments, "config_version")
    if not isinstance(version, int) or version < 1:
        raise ValueError("config-version must be a positive integer")
    return version


def _settings(arguments: argparse.Namespace) -> dict[str, object]:
    configuration: dict[str, object] = {}
    path = optional_string(arguments, "config_file")
    if path is not None:
        stated = read_json(path)
        if not isinstance(stated, dict):
            raise ValueError(f"{path} must hold a JSON object of configuration fields")
        configuration.update(cast(dict[str, object], stated))
    for entry in strings(arguments, "settings"):
        name, separator, value = entry.partition("=")
        if not separator or not name.strip():
            raise ValueError(f"invalid setting {entry!r}; expected FIELD=VALUE")
        configuration[name] = value
    return configuration


def execute_server(arguments: argparse.Namespace, server: str, api_key: str) -> object:
    kind = required_string(arguments, "kind")
    command = command_for(kind, argument(arguments, "action"))
    if command is not None:
        path, body = request_for(command, arguments)
        if command.text:
            raw = http_bytes(server, api_key, command.method, path, body, timeout=command.wait)
            return PlainText(raw)
        return http_json(server, api_key, command.method, path, body, timeout=command.wait)
    if kind in ("resolve", "resolve-path"):
        return http_json(
            server,
            api_key,
            "POST",
            f"/api/v1/{kind}",
            ResolveBody(
                input_=required_string(arguments, "release"),
                targets=list(strings(arguments, "target")),
            ).to_dict(),
        )

    if kind == "cutoff-unmet":
        return http_json(server, api_key, "GET", f"/api/v1/cutoff-unmet{_scope(arguments)}")
    if kind == "upgrade":
        query = _scope(arguments)
        category = _category(arguments)
        if category:
            query = f"{query}{'&' if query else '?'}category={quote(category)}"
        return http_json(
            server,
            api_key,
            "POST",
            f"/api/v1/upgrades{query}",
            timeout=cast(float, argument(arguments, "wait")),
        )
    if kind == "plugin":
        selected = optional_string(arguments, "kind_filter")
        query = f"?kind={quote(selected, safe='')}" if selected else ""
        return http_json(server, api_key, "GET", f"/api/v1/plugins{query}")

    action = required_string(arguments, "action")
    key = optional_string(arguments, "key")
    if kind == "request":
        if action == "default-limits":
            return _request_default_limits_over_http(arguments, server, api_key)
        return _request_defaults_over_http(arguments, server, api_key)
    if kind == "user":
        return _user_over_http(arguments, server, api_key, action)
    if kind == "acquisition":
        return _acquisition_over_http(arguments, server, api_key, action, key)
    if kind in INSTANCE_COLLECTIONS:
        return _instance_over_http(arguments, server, api_key, kind, action, key)
    if kind == "quality-profile":
        return _profile_over_http(arguments, server, api_key, action, key)
    if kind == "custom-format":
        if action in ("add", "update"):
            body = format_body(arguments).to_dict()
            if action == "add":
                return http_json(server, api_key, "POST", "/api/v1/custom-formats", body)
            return http_json(
                server,
                api_key,
                "PUT",
                f"/api/v1/custom-formats/{quote(str(body['key']), safe='')}",
                body,
            )
        if action == "list":
            return http_json(server, api_key, "GET", "/api/v1/custom-formats")
        if key is None:
            raise ValueError("key is required")
        method = "GET" if action == "show" else "DELETE"
        return http_json(server, api_key, method, f"/api/v1/custom-formats/{quote(key, safe='')}")
    if kind == "root-folder":
        if action == "list":
            return http_json(server, api_key, "GET", "/api/v1/root-folders")
        if key is None:
            raise ValueError("key is required")
        if action == "add":
            return http_json(
                server,
                api_key,
                "POST",
                "/api/v1/root-folders",
                RootFolderBody(path=key, name=optional_string(arguments, "name")).to_dict(),
            )
        # The path's own separators stay raw: a front proxy may refuse an
        # encoded ``%2F`` outright (Apache's default), and the host restores
        # a leading ``/`` a proxy merged away.
        address = f"/api/v1/root-folders/{quote(key)}"
        if action == "rename":
            body = RootFolderNameBody(name=optional_string(arguments, "name")).to_dict()
            return http_json(server, api_key, "PUT", address, body)
        method = "GET" if action == "show" else "DELETE"
        return http_json(server, api_key, method, address)
    collection = "movies" if kind == "movie" else "series"
    if action in ("add", "update"):
        body = (movie_body(arguments) if kind == "movie" else series_body(arguments)).to_dict()
        if action == "add":
            return http_json(server, api_key, "POST", f"/api/v1/{collection}", body)
        return http_json(
            server,
            api_key,
            "PUT",
            f"/api/v1/{collection}/{quote(str(body['key']), safe='')}",
            body,
        )
    if action == "list":
        return http_json(server, api_key, "GET", f"/api/v1/{collection}")
    if key is None:
        raise ValueError("key is required")
    method = "GET" if action == "show" else "DELETE"
    return http_json(server, api_key, method, f"/api/v1/{collection}/{quote(key, safe='')}")


def _profile_over_http(
    arguments: argparse.Namespace,
    server: str,
    api_key: str,
    action: str,
    key: str | None,
) -> object:
    if action == "definitions":
        return http_json(server, api_key, "GET", "/api/v1/quality-definitions")
    if action in ("add", "update"):
        body = profile_body(arguments).to_dict()
        if action == "add":
            return http_json(server, api_key, "POST", "/api/v1/quality-profiles", body)
        return http_json(
            server,
            api_key,
            "PUT",
            f"/api/v1/quality-profiles/{quote(required_string(arguments, 'key'), safe='')}",
            body,
        )
    if action == "list":
        return http_json(server, api_key, "GET", "/api/v1/quality-profiles")
    if action == "assignment":
        owner, title_key = split_target(required_string(arguments, "target"))
        return http_json(
            server,
            api_key,
            "GET",
            f"/api/v1/quality-profile-assignments/{quote(owner, safe='')}"
            f"/{quote(title_key, safe='')}",
        )
    if key is None:
        raise ValueError("key is required")
    if action == "assign":
        return http_json(
            server,
            api_key,
            "PUT",
            "/api/v1/quality-profile-assignments",
            ProfileAssignmentBody(
                target=required_string(arguments, "target"), profile=key
            ).to_dict(),
        )
    method = "GET" if action == "show" else "DELETE"
    return http_json(server, api_key, method, f"/api/v1/quality-profiles/{quote(key, safe='')}")


def _request_defaults_over_http(arguments: argparse.Namespace, server: str, api_key: str) -> object:
    path = "/api/v1/requests/defaults"
    kind = optional_string(arguments, "request_kind")
    folder = optional_string(arguments, "root_folder")
    profile = optional_string(arguments, "profile")
    variant = optional_string(arguments, "variant")
    clear = argument(arguments, "clear") is True
    if variant is not None:
        if kind is None:
            raise CliUsageError("to set a variant's defaults, give KIND")
        if clear == (folder is not None or profile is not None):
            raise CliUsageError("give --root-folder or --profile, or --clear alone")
        if not clear and (folder is None or profile is None):
            saved = _saved_variant(http_json(server, api_key, "GET", path), kind, variant)
            folder = folder or saved.get("root_folder_key")
            profile = profile or saved.get("profile_key")
        body = RequestDefaultsBody(
            kind=kind, variant=variant, root_folder_key=folder, profile_key=profile
        )
    else:
        if clear:
            raise CliUsageError("--clear goes with --variant")
        if kind is None and folder is None and profile is None:
            return http_json(server, api_key, "GET", path)
        if kind is None or folder is None or profile is None:
            raise CliUsageError("to set defaults, give KIND, --root-folder and --profile")
        body = RequestDefaultsBody(kind=kind, root_folder_key=folder, profile_key=profile)
    return http_json(server, api_key, "PUT", path, body.to_dict())


def _saved_variant(listed: object, kind: str, variant: str) -> dict[str, str | None]:
    """The stored pair of one variant. Refused when it is not listed, since a
    write would then clear the choice left out."""

    for entry in cast(list[dict[str, object]], listed):
        if entry.get("kind") == kind:
            for one in cast(list[dict[str, str | None]], entry.get("variants")):
                if one.get("variant") == variant:
                    return one
    raise LookupError(f"no {variant!r} variant of {kind!r} is listed")


def _request_default_limits_over_http(
    arguments: argparse.Namespace, server: str, api_key: str
) -> object:
    entries = [
        DefaultAllowanceBody(kind=kind, allowed=allowed, weekly_limit=limit if allowed else UNSET)
        for kind, allowed, limit in allowances(arguments)
    ]
    if not entries:
        raise CliUsageError("give at least one KIND=LIMIT")
    body = DefaultAllowancesBody(allowances=entries)
    return http_json(server, api_key, "PUT", "/api/v1/requests/default-allowances", body.to_dict())


def _allowance_bodies(arguments: argparse.Namespace) -> list[RequestAllowanceBody]:
    # ``off`` states no limit, so the host keeps the stored one.
    return [
        RequestAllowanceBody(kind=kind, allowed=allowed, weekly_limit=limit if allowed else UNSET)
        for kind, allowed, limit in allowances(arguments)
    ]


def _request_mutation_payload(
    arguments: argparse.Namespace,
) -> tuple[
    list[RequestAllowanceBody] | Unset,
    list[str] | Unset,
    bool | Unset,
]:
    use_defaults = argument(arguments, "use_defaults") is True
    reset_kinds = list(strings(arguments, "reset_kind"))
    changed = _allowance_bodies(arguments)
    if use_defaults and (changed or reset_kinds):
        raise CliUsageError("cannot combine --use-defaults with --reset-kind or KIND=LIMIT")
    if not use_defaults and not changed and not reset_kinds:
        raise CliUsageError("give --use-defaults, --reset-kind KIND, or at least one KIND=LIMIT")
    return (
        changed if changed else UNSET,
        reset_kinds if reset_kinds else UNSET,
        True if use_defaults else UNSET,
    )


def _resolve_import_server(server: str, api_key: str, chosen_key: str | None) -> str:
    if chosen_key is not None and chosen_key.strip():
        return chosen_key.strip()
    listed = http_json(server, api_key, "GET", "/api/v1/users/import-sources")
    sources = [
        cast(dict[str, object], item)
        for item in (cast(list[object], listed) if isinstance(listed, list) else [])
        if isinstance(item, dict) and item.get("enabled") is True
    ]
    if len(sources) == 1:
        return str(sources[0]["key"])
    if not sources:
        raise CliUsageError(
            "no enabled auth-capable media server is connected; add one under Settings -> Media servers"
        )
    keys = ", ".join(str(item["key"]) for item in sources)
    raise CliUsageError(f"more than one media server is connected; pass --server KEY ({keys})")


def _user_over_http(
    arguments: argparse.Namespace, server: str, api_key: str, action: str
) -> object:
    if action == "list":
        return http_json(server, api_key, "GET", "/api/v1/users")
    if action == "external-sign-in":
        state = optional_string(arguments, "state")
        if state is None:
            return http_json(server, api_key, "GET", "/api/v1/users/external-sign-in")
        body = ExternalSignInSettingsBody(auto_create=state == "on")
        return http_json(server, api_key, "PUT", "/api/v1/users/external-sign-in", body.to_dict())
    if action == "import-list":
        server_key = _resolve_import_server(server, api_key, optional_string(arguments, "server"))
        return http_json(
            server,
            api_key,
            "GET",
            f"/api/v1/users/import-candidates?server_key={quote(server_key, safe='')}",
            timeout=PLUGIN_WAIT_SECONDS,
        )
    if action == "import":
        server_key = _resolve_import_server(server, api_key, optional_string(arguments, "server"))
        role_arg = optional_string(arguments, "role")
        asked = _allowance_bodies(arguments)
        imported = ImportUsersBody(
            server_key=server_key,
            external_user_ids=list(strings(arguments, "external_id")),
            role=UNSET if role_arg is None else check_import_users_body_role_type_0(role_arg),
            requests=asked or UNSET,
        )
        return http_json(
            server,
            api_key,
            "POST",
            "/api/v1/users/import",
            imported.to_dict(),
            timeout=PLUGIN_WAIT_SECONDS,
        )
    if action == "bulk-requests":
        usernames = list(strings(arguments, "user"))
        listed = http_json(server, api_key, "GET", "/api/v1/users")
        users_list: list[dict[str, object]] = (
            cast(list[dict[str, object]], listed) if isinstance(listed, list) else []
        )
        by_key = {
            key: entry
            for entry in users_list
            if isinstance(name := entry.get("username"), str)
            and (key := _username_key(name)) is not None
        }
        seen_keys: set[str] = set()
        target_ids: list[int] = []
        for raw_name in usernames:
            wanted_key = _username_key(raw_name)
            if wanted_key is None or wanted_key not in by_key:
                raise LookupError(f"unknown user: {raw_name!r}")
            if wanted_key in seen_keys:
                raise CliUsageError(f"duplicate user: {raw_name!r}")
            seen_keys.add(wanted_key)
            target_ids.append(int(cast(int, by_key[wanted_key]["id"])))
        req_bodies, reset_kinds, reset_all = _request_mutation_payload(arguments)
        bulk_body = BulkUserRequestsBody(
            user_ids=target_ids,
            requests=req_bodies,
            reset_request_kinds=reset_kinds,
            reset_all_requests=reset_all,
        )
        return http_json(
            server, api_key, "POST", "/api/v1/users/bulk-requests", bulk_body.to_dict()
        )
    username = required_string(arguments, "username")
    if action in ("add", "create"):
        asked = _allowance_bodies(arguments)
        created = UserBody(
            username=username,
            password=read_password(arguments),
            role=check_user_body_role(required_string(arguments, "role")),
            requests=asked or UNSET,
        )
        return http_json(server, api_key, "POST", "/api/v1/users", created.to_dict())
    # Accounts are addressed by id on the wire and by name here; the lookup
    # uses the host's own key, so any spelling that signs in also matches.
    wanted = _username_key(username)
    listed = http_json(server, api_key, "GET", "/api/v1/users")
    users: list[dict[str, object]] = (
        cast(list[dict[str, object]], listed) if isinstance(listed, list) else []
    )
    matches = [
        entry
        for entry in users
        if wanted is not None
        and isinstance(name := entry.get("username"), str)
        and _username_key(name) == wanted
    ]
    if not matches:
        raise LookupError(f"unknown user: {username!r}")
    path = f"/api/v1/users/{quote(str(matches[0]['id']), safe='')}"
    if action == "link":
        server_key = _resolve_import_server(server, api_key, optional_string(arguments, "server"))
        link_body = LinkUserBody(
            server_key=server_key,
            external_user_id=required_string(arguments, "external_id"),
        )
        return http_json(
            server,
            api_key,
            "POST",
            f"{path}/link",
            link_body.to_dict(),
            timeout=PLUGIN_WAIT_SECONDS,
        )
    if action == "unlink":
        unlink_body = UnlinkUserBody(password=read_password(arguments))
        return http_json(server, api_key, "POST", f"{path}/unlink", unlink_body.to_dict())
    if action == "set-requests":
        req_bodies, reset_kinds, reset_all = _request_mutation_payload(arguments)
        changed = UserUpdateBody(
            requests=req_bodies,
            reset_request_kinds=reset_kinds,
            reset_all_requests=reset_all,
        )
        return http_json(server, api_key, "PUT", path, changed.to_dict())
    if action == "remove":
        return http_json(server, api_key, "DELETE", path)
    if action == "set-role":
        return http_json(
            server,
            api_key,
            "PUT",
            path,
            UserUpdateBody(
                role=check_user_update_body_role_type_0(required_string(arguments, "role"))
            ).to_dict(),
        )
    change = UserUpdateBody(password=read_password(arguments))
    return http_json(server, api_key, "PUT", path, change.to_dict())

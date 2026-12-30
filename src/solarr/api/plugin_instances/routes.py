"""Plugin instances of each kind, installed plugins and indexer status."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import replace
from typing import Any

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, Field

from solarr.accounts.service import Principal
from solarr.api.kernel import LibraryRead, Runtime, RuntimeDep, SettingsManage, problem
from solarr.api.plugin_instances.models import (
    IndexerStatusResponse,
    InstanceTestResponse,
    PluginInstanceResponse,
    PluginManifestResponse,
)
from solarr.api.plugin_instances.payloads import plugin_manifest_payload
from solarr.api.shared import RemovedResponse
from solarr.plugins.indexers import InstanceStatus
from solarr.plugins.lifecycle import InstanceNameTaken, PluginInstanceService
from solarr.plugins.provider_status import status_payload
from solarr.plugins.registry import ActivationError
from solarr.storage.plugins import PluginInstance
from solarr_plugin_api import PluginManifest


class _InstanceFields(BaseModel):
    name: str
    plugin_id: str
    config_schema_version: int = 1
    configuration: dict[str, str]
    enabled: bool = True
    provenance: str | None = None
    notification_events: list[str] | None = None
    tag_ids: list[int] = Field(default_factory=list[int])


class InstanceBody(_InstanceFields):
    #: Omitted or null, the host derives one from ``name``. A blank key is
    #: refused like any other invalid one; a key cannot change later.
    key: str | None = None


class InstanceUpdateBody(_InstanceFields):
    key: str
    retain_secret_fields: list[str] = Field(default_factory=list)


class InstanceTestBody(BaseModel):
    plugin_id: str
    config_schema_version: int = 1
    configuration: dict[str, str]
    instance_key: str | None = None
    retain_secret_fields: list[str] = Field(default_factory=list)


def _name_taken(error: InstanceNameTaken) -> HTTPException:
    """A provider name clash, said so a client can put it at the name.

    The route names the kind, so the refusal carries the name it refused and
    the host's own sentence for clients that only show one.
    """

    return HTTPException(
        status.HTTP_422_UNPROCESSABLE_CONTENT,
        {"code": "name_taken", "name": error.name, "message": str(error)},
    )


def _readable(payload: dict[str, object], principal: Principal) -> dict[str, object]:
    """An instance as a caller who may read the library but not settings sees it.

    Masking covers declared secrets, but an address can be a credential too: a
    chat webhook carries its token in the URL. Configuration is a settings
    concern, so only a caller who manages settings reads any of it.
    """

    if principal.allows("settings.manage"):
        return payload
    return {**payload, "configuration": {}}


def _instance_payload(
    status_value: InstanceStatus, manifests: Sequence[PluginManifest]
) -> dict[str, object]:
    instance = status_value.instance
    names = {manifest.plugin_id: manifest.display_name for manifest in manifests}
    return {
        "id": instance.id,
        "key": instance.key,
        "name": instance.name,
        "plugin_id": instance.plugin_id,
        "plugin_display_name": names.get(instance.plugin_id),
        "config_schema_version": instance.config_schema_version,
        "configuration": dict(status_value.configuration),
        "enabled": instance.enabled,
        "provenance": instance.provenance,
        "notification_events": instance.notification_events,
        "tag_ids": list(instance.tag_ids),
        "status": status_value.status,
        "message": status_value.message,
    }


def _instance(body: _InstanceFields, key: str) -> PluginInstance:
    return PluginInstance(
        None,
        key,
        body.name,
        body.plugin_id,
        body.config_schema_version,
        body.configuration,
        body.enabled,
        body.provenance,
        None if body.notification_events is None else tuple(body.notification_events),
        tuple(body.tag_ids),
    )


def build_router() -> APIRouter:
    router = APIRouter()

    def _register_instance_routes(
        path: str, service: Callable[[Runtime], PluginInstanceService[Any]], *, noun: str
    ) -> None:
        """The five instance operations plus a test, for one plugin kind.

        ``noun`` names the operations rather than the path, because a generated
        client reads ``addIndexer`` and ``addDownloadClient`` as the separate
        calls they are; deriving one name for all four kinds would collide.
        """

        @router.post(
            f"/api/v1/{path}/test",
            operation_id=f"test{noun}",
            response_model=InstanceTestResponse,
            dependencies=[SettingsManage],
        )
        def test_instance(body: InstanceTestBody, host: RuntimeDep) -> dict[str, object]:
            try:
                result = service(host).test(
                    body.plugin_id,
                    body.config_schema_version,
                    body.configuration,
                    instance_key=body.instance_key,
                    retain_secret_fields=body.retain_secret_fields,
                )
            except (ActivationError, LookupError, TypeError, ValueError) as error:
                raise problem(error) from None
            return {"ok": result.ok, "message": result.message}

        @router.post(
            f"/api/v1/{path}",
            operation_id=f"add{noun}",
            response_model=PluginInstanceResponse,
            dependencies=[SettingsManage],
        )
        def add_instance(body: InstanceBody, host: RuntimeDep) -> dict[str, object]:
            def add() -> dict[str, object]:
                key = service(host).free_key(body.name) if body.key is None else body.key
                return _instance_payload(
                    service(host).add(_instance(body, key), distinct_name=True),
                    service(host).manifests,
                )

            try:
                return host.writes.run(add)
            except InstanceNameTaken as error:
                raise _name_taken(error) from None
            except (ActivationError, FileExistsError, LookupError, TypeError, ValueError) as error:
                raise problem(error) from None

        @router.get(
            f"/api/v1/{path}",
            operation_id=f"list{noun}s",
            response_model=list[PluginInstanceResponse],
        )
        def list_instances(host: RuntimeDep, _auth: LibraryRead) -> list[dict[str, object]]:
            manifests = service(host).manifests
            return [
                _readable(_instance_payload(item, manifests), _auth)
                for item in service(host).list()
            ]

        @router.get(
            f"/api/v1/{path}/{{key}}",
            operation_id=f"get{noun}",
            response_model=PluginInstanceResponse,
        )
        def get_instance(key: str, host: RuntimeDep, _auth: LibraryRead) -> dict[str, object]:
            try:
                return _readable(
                    _instance_payload(service(host).get(key), service(host).manifests), _auth
                )
            except LookupError as error:
                raise problem(error) from None

        @router.put(
            f"/api/v1/{path}/{{key}}",
            operation_id=f"update{noun}",
            response_model=PluginInstanceResponse,
            dependencies=[SettingsManage],
        )
        def update_instance(
            key: str, body: InstanceUpdateBody, host: RuntimeDep
        ) -> dict[str, object]:
            if key != body.key:
                raise HTTPException(
                    status.HTTP_422_UNPROCESSABLE_CONTENT, "path and body keys differ"
                )

            def update() -> dict[str, object]:
                candidate = _instance(body, key)
                fields = body.model_fields_set
                if not {"notification_events", "tag_ids", "provenance"} <= fields:
                    current = service(host).get(key).instance
                    candidate = replace(
                        candidate,
                        notification_events=(
                            candidate.notification_events
                            if "notification_events" in fields
                            else current.notification_events
                        ),
                        tag_ids=candidate.tag_ids if "tag_ids" in fields else current.tag_ids,
                        provenance=(
                            candidate.provenance if "provenance" in fields else current.provenance
                        ),
                    )
                return _instance_payload(
                    service(host).replace(
                        candidate,
                        retain_secret_fields=body.retain_secret_fields,
                        distinct_name=True,
                    ),
                    service(host).manifests,
                )

            try:
                return host.writes.run(update)
            except InstanceNameTaken as error:
                raise _name_taken(error) from None
            except (ActivationError, LookupError, TypeError, ValueError) as error:
                raise problem(error) from None

        @router.delete(
            f"/api/v1/{path}/{{key}}",
            operation_id=f"remove{noun}",
            response_model=RemovedResponse,
            dependencies=[SettingsManage],
        )
        def remove_instance(key: str, host: RuntimeDep) -> dict[str, object]:
            try:
                service(host).remove(key)
            except LookupError as error:
                raise problem(error) from None
            return {"key": key, "removed": True}

    @router.get(
        "/api/v1/indexer-status",
        operation_id="listIndexerStatus",
        response_model=list[IndexerStatusResponse],
        dependencies=[LibraryRead],
    )
    def list_indexer_status(host: RuntimeDep) -> list[dict[str, object]]:
        """Each indexer's failure back-off, as upstream's indexer status resource (ADR-0059).

        Only indexers that have failed since they last fully recovered are
        listed; ``disabled`` says whether searches and RSS skip it now.
        """

        return [
            dict(status_payload(status, host.indexers.display_name(status.key), disabled))
            for status, disabled in host.indexers.statuses()
            if status.escalation_level > 0
        ]

    _register_instance_routes("indexers", lambda host: host.indexers, noun="Indexer")
    _register_instance_routes(
        "download-clients", lambda host: host.download_clients, noun="DownloadClient"
    )
    _register_instance_routes(
        "metadata-providers", lambda host: host.metadata_providers, noun="MetadataProvider"
    )
    _register_instance_routes("media-servers", lambda host: host.media_servers, noun="MediaServer")
    _register_instance_routes("notifiers", lambda host: host.notifiers, noun="Notifier")

    @router.get(
        "/api/v1/plugins",
        operation_id="listPlugins",
        response_model=list[PluginManifestResponse],
        dependencies=[LibraryRead],
    )
    def list_plugins(host: RuntimeDep, kind: str | None = None) -> list[dict[str, object]]:
        """Every installed plugin, or one kind of them.

        Instances are configured against these fields, so a client that could
        not read them would be configuring from documentation instead of from
        the host it is talking to.
        """

        services: Mapping[str, PluginInstanceService[Any]] = {
            "indexer": host.indexers,
            "download-client": host.download_clients,
            "metadata-provider": host.metadata_providers,
            "media-server": host.media_servers,
            "notifier": host.notifiers,
        }
        if kind is not None and kind not in services:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT, f"unknown plugin kind: {kind!r}"
            )
        chosen = (services[kind],) if kind is not None else tuple(services.values())
        return [
            plugin_manifest_payload(manifest)
            for service in chosen
            for manifest in service.manifests
        ]

    return router

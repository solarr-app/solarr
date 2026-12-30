"""Naming schemes and their previews."""

from __future__ import annotations

from collections.abc import Sequence

from fastapi import APIRouter
from pydantic import BaseModel

from solarr import api_models as wire
from solarr.library.naming import NamingConfig, NamingRejectedError
from solarr.media import NamingExample
from solarr.routes.kernel import LibraryRead, RuntimeDep, SettingsManage, problem


class NamingBody(BaseModel):
    """Naming settings to preview or save; an omitted setting keeps its value."""

    values: dict[str, str]


def _naming_examples(examples: Sequence[NamingExample]) -> list[dict[str, object]]:
    return [{"key": example.key, "path": example.path} for example in examples]


def _naming_scheme(config: NamingConfig) -> dict[str, object]:
    return {
        "owner": config.owner,
        "fields": [
            {
                "key": field.key,
                "role": field.role,
                "value": config.values[field.key],
                "default": field.default,
                "tokens": [{"name": rule.name, "numeric": rule.numeric} for rule in field.tokens],
                "choices": list(field.choices),
            }
            for field in config.fields
        ],
        "examples": _naming_examples(config.examples),
    }


def build_router() -> APIRouter:
    router = APIRouter()

    # -- Naming (ADR-0050) -------------------------------------------------

    @router.get(
        "/api/v1/naming",
        operation_id="readNaming",
        response_model=wire.NamingSettingsResponse,
        dependencies=[LibraryRead],
    )
    def read_naming(host: RuntimeDep) -> dict[str, object]:
        off = host.media_types.disabled_owners()
        return {
            "schemes": [
                _naming_scheme(host.naming.config(owner))
                for owner in host.naming.owners()
                if owner not in off
            ]
        }

    @router.put(
        "/api/v1/naming/{owner}",
        operation_id="updateNaming",
        response_model=wire.NamingSchemeResponse,
        dependencies=[SettingsManage],
    )
    def update_naming(owner: str, body: NamingBody, host: RuntimeDep) -> dict[str, object]:
        # Saving names future folders and imports only; nothing on disk moves.
        try:
            return _naming_scheme(host.naming.save(owner, body.values))
        except (LookupError, NamingRejectedError, ValueError) as error:
            raise problem(error) from None

    @router.post(
        "/api/v1/naming/{owner}/preview",
        operation_id="previewNaming",
        response_model=wire.NamingPreviewResponse,
        dependencies=[LibraryRead],
    )
    def preview_naming(owner: str, body: NamingBody, host: RuntimeDep) -> dict[str, object]:
        try:
            preview = host.naming.preview(owner, body.values)
        except (LookupError, ValueError) as error:
            raise problem(error) from None
        return {
            "owner": preview.owner,
            "values": dict(preview.values),
            "problems": dict(preview.problems),
            "examples": _naming_examples(preview.examples),
        }

    return router

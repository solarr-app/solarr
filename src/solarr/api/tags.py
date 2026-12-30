"""Tags and the tags on a library title."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel

from solarr.api.kernel import LibraryManage, LibraryRead, RuntimeDep, SettingsManage, problem
from solarr.media import LibraryTarget
from solarr.storage.tags import TagReferencedError


class TagBody(BaseModel):
    label: str


class TagAssignmentBody(BaseModel):
    tag_ids: list[int]


def _tag_referenced(error: TagReferencedError) -> HTTPException:
    """A tag still in use, with what uses it counted.

    The counts are what a person needs to go and remove it, so they are given
    as numbers a client can say in its own words, not only inside the sentence.
    """

    return HTTPException(
        status.HTTP_422_UNPROCESSABLE_CONTENT,
        {
            "code": "tag_referenced",
            "titles": error.references.targets,
            "indexers": error.references.indexers,
            "message": str(error),
        },
    )


def build_router() -> APIRouter:
    router = APIRouter()

    # -- Native tags --------------------------------------------------------

    @router.get(
        "/api/v1/tags",
        operation_id="listTags",
        response_model=list[TagResponse],
        dependencies=[LibraryRead],
    )
    def list_tags(host: RuntimeDep) -> list[dict[str, object]]:
        return [{"id": tag.id, "label": tag.label} for tag in host.tags.list()]

    @router.post(
        "/api/v1/tags",
        operation_id="createTag",
        response_model=TagResponse,
        status_code=status.HTTP_201_CREATED,
        dependencies=[SettingsManage],
    )
    def create_tag(body: TagBody, host: RuntimeDep) -> dict[str, object]:
        try:
            tag = host.writes.run(lambda: host.tags.add(body.label))
        except (FileExistsError, TypeError, ValueError) as error:
            raise problem(error) from None
        return {"id": tag.id, "label": tag.label}

    @router.put(
        "/api/v1/tags/{tag_id}",
        operation_id="updateTag",
        response_model=TagResponse,
        dependencies=[SettingsManage],
    )
    def update_tag(tag_id: int, body: TagBody, host: RuntimeDep) -> dict[str, object]:
        try:
            tag = host.writes.run(lambda: host.tags.rename(tag_id, body.label))
        except (FileExistsError, LookupError, TypeError, ValueError) as error:
            raise problem(error) from None
        return {"id": tag.id, "label": tag.label}

    @router.delete(
        "/api/v1/tags/{tag_id}",
        operation_id="removeTag",
        response_model=TagRemovedResponse,
        dependencies=[SettingsManage],
    )
    def remove_tag(tag_id: int, host: RuntimeDep) -> dict[str, object]:
        try:
            host.writes.run(lambda: host.tags.remove(tag_id))
        except TagReferencedError as error:
            raise _tag_referenced(error) from None
        except LookupError as error:
            raise problem(error) from None
        return {"id": tag_id, "removed": True}

    @router.get(
        "/api/v1/library/{owner}/{key}/tags",
        operation_id="readTargetTags",
        response_model=TagAssignmentResponse,
        dependencies=[LibraryRead],
    )
    def read_target_tags(owner: str, key: str, host: RuntimeDep) -> dict[str, object]:
        target = LibraryTarget(owner, key)
        if not host.reads.owned(target):
            raise problem(LookupError("this title is not in the library"))
        return {"owner": owner, "key": key, "tag_ids": list(host.tags.tag_ids(target))}

    @router.put(
        "/api/v1/library/{owner}/{key}/tags",
        operation_id="updateTargetTags",
        response_model=TagAssignmentResponse,
        dependencies=[LibraryManage],
    )
    def update_target_tags(
        owner: str,
        key: str,
        body: TagAssignmentBody,
        host: RuntimeDep,
    ) -> dict[str, object]:
        try:
            assigned = host.writes.run(
                lambda: host.tags.replace(LibraryTarget(owner, key), body.tag_ids)
            )
        except (LookupError, TypeError, ValueError) as error:
            raise problem(error) from None
        return {"owner": owner, "key": key, "tag_ids": list(assigned)}

    return router


class TagResponse(BaseModel):
    id: int
    label: str


class TagAssignmentResponse(BaseModel):
    owner: str
    key: str
    tag_ids: list[int]


class TagRemovedResponse(BaseModel):
    id: int
    removed: bool

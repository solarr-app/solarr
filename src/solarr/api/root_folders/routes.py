"""Root folders and the directory browser that picks them."""

from __future__ import annotations

from collections.abc import Callable

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, ConfigDict

from solarr.api.kernel import LibraryManage, LibraryRead, RuntimeDep, SettingsManage, problem
from solarr.api.root_folders.directory_listing import InvalidDirectoryPath
from solarr.api.root_folders.models import DirectoryListingResponse, RootFolderResponse
from solarr.api.root_folders.payloads import root_folder_payload
from solarr.api.shared import RemovedResponse
from solarr.storage.folders import RootFolder


class RootFolderBody(BaseModel):
    # Forbidden, so a client still sending the former ``key`` is told.
    model_config = ConfigDict(extra="forbid")

    #: The directory, which is also the folder's key: stored without
    #: surrounding whitespace or a trailing ``/``.
    path: str
    #: An optional label shown alongside the path; blank means none.
    name: str | None = None


class RootFolderNameBody(BaseModel):
    """A root folder's new label; null or blank clears it."""

    model_config = ConfigDict(extra="forbid")

    name: str | None = None


def _folder_address[T](path: str, act: Callable[[str], T]) -> T:
    """Act on the root folder a route path names.

    The path as received first; then, for a relative-looking one, with its
    leading ``/`` restored, which a proxy merging ``//`` into ``/`` strips.
    A folder genuinely stored under a relative path still matches first.
    """

    try:
        return act(path)
    except LookupError:
        if path.startswith("/"):
            raise
    return act(f"/{path}")


def build_router() -> APIRouter:
    router = APIRouter()

    @router.post(
        "/api/v1/root-folders",
        operation_id="addRootFolder",
        response_model=RootFolderResponse,
        status_code=status.HTTP_201_CREATED,
        dependencies=[SettingsManage],
    )
    def add_root_folder(body: RootFolderBody, host: RuntimeDep) -> dict[str, object]:
        try:
            return root_folder_payload(
                host.root_folders.add(RootFolder(None, body.path, body.name))
            )
        except (FileExistsError, TypeError, ValueError) as error:
            raise problem(error) from None

    @router.get(
        "/api/v1/root-folders",
        operation_id="listRootFolders",
        response_model=list[RootFolderResponse],
        dependencies=[LibraryRead],
    )
    def list_root_folders(host: RuntimeDep) -> list[dict[str, object]]:
        return [root_folder_payload(folder) for folder in host.root_folders.list()]

    @router.get(
        "/api/v1/filesystem/directories",
        operation_id="browseDirectories",
        response_model=DirectoryListingResponse,
        dependencies=[LibraryManage],
    )
    def list_filesystem_directories(
        host: RuntimeDep,
        path: str | None = None,
    ) -> DirectoryListingResponse:
        """List server-visible child directories for an authenticated chooser."""

        try:
            listing = host.directories.list(path)
        except InvalidDirectoryPath:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT,
                "path must be an absolute filesystem path",
            ) from None
        except FileNotFoundError:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "directory does not exist") from None
        except NotADirectoryError:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT, "path is not a directory"
            ) from None
        except PermissionError:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "directory cannot be read") from None
        return DirectoryListingResponse.model_validate(listing, from_attributes=True)

    # A root folder is addressed by its path. The ``:path`` converter
    # lets the path's own separators through: ``/root-folders//media/tv`` and
    # ``/root-folders/%2Fmedia%2Ftv`` both address ``/media/tv``. A proxy that
    # merges ``//`` leaves ``media/tv``; ``_folder_address`` puts the root back.

    @router.get(
        "/api/v1/root-folders/{path:path}",
        operation_id="getRootFolder",
        response_model=RootFolderResponse,
        dependencies=[LibraryRead],
    )
    def get_root_folder(path: str, host: RuntimeDep) -> dict[str, object]:
        try:
            return root_folder_payload(_folder_address(path, host.root_folders.get))
        except LookupError as error:
            raise problem(error) from None

    @router.put(
        "/api/v1/root-folders/{path:path}",
        operation_id="renameRootFolder",
        response_model=RootFolderResponse,
        dependencies=[SettingsManage],
    )
    def rename_root_folder(
        path: str, body: RootFolderNameBody, host: RuntimeDep
    ) -> dict[str, object]:
        try:
            return root_folder_payload(
                _folder_address(path, lambda key: host.root_folders.rename(key, body.name))
            )
        except LookupError as error:
            raise problem(error) from None

    @router.delete(
        "/api/v1/root-folders/{path:path}",
        operation_id="removeRootFolder",
        response_model=RemovedResponse,
        dependencies=[SettingsManage],
    )
    def remove_root_folder(path: str, host: RuntimeDep) -> dict[str, object]:
        # The targets under it survive and simply stop naming a root: deleting
        # a folder record is forgetting where content sits, not deleting it.
        try:
            removed = _folder_address(path, host.root_folders.remove)
        except LookupError as error:
            raise problem(error) from None
        return {"key": removed, "removed": True}

    return router

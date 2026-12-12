"""The face models the user installs themselves (API section on the runtime; M8 step 5, R6).

`GET /runtime/models` says what the application needs, the licence it comes under and the size
and SHA-256 each file must have, and whether it is installed. `POST /runtime/models/install`
takes the folder or the zip the user obtained and installs it after checking every file against
that table. The optional download requires explicit acceptance of the research terms. After an
install the processing configuration is prepared again, so the package is usable without a restart.
"""

import asyncio
from pathlib import Path
from typing import Annotated, Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field, field_validator

from backend.api.dependencies import Library, get_backend
from backend.api.errors import ApiError
from backend.api.library_profile import LibraryProfile
from backend.api.startup import Backend
from backend.app.runtime import model_download, model_install
from backend.app.runtime.model_download import ModelDownloadError
from backend.app.runtime.model_install import ModelSourceError, install_models
from backend.app.runtime.package_store import PackageExistsError, PackageInstallError

router = APIRouter(prefix="/runtime/models", tags=["runtime"])


class ModelFile(BaseModel):
    name: str
    size_bytes: int
    sha256: str


class ModelsState(BaseModel):
    package_key: str
    installed: bool
    licence: str
    source_url: str
    files: list[ModelFile]


class InstallModelsRequest(BaseModel):
    path: str = Field(min_length=1)

    @field_validator("path")
    @classmethod
    def _absolute(cls, value: str) -> str:
        if not Path(value).is_absolute():
            raise ValueError("the path must be absolute")
        return value


class DownloadModelsRequest(BaseModel):
    accept_research_terms: Literal[True]

    @field_validator("accept_research_terms", mode="before")
    @classmethod
    def _explicit_confirmation(cls, value: object) -> object:
        if value is not True:
            raise ValueError("explicit confirmation is required")
        return value


class DownloadProgress(BaseModel):
    phase: Literal["idle", "downloading", "verifying_installing", "completed", "failed"]
    received_bytes: int
    total_bytes: int


def _state(library: Library) -> ModelsState:
    return ModelsState(
        package_key=model_install.PACKAGE_KEY,
        installed=library.packages.get(model_install.PACKAGE_KEY) is not None,
        licence=model_install.LICENCE,
        source_url=model_install.SOURCE_URL,
        files=[
            ModelFile(name=known.name, size_bytes=known.size_bytes, sha256=known.sha256)
            for known in model_install.KNOWN_FILES
        ],
    )


@router.get("")
def get_models(library: Library) -> ModelsState:
    return _state(library)


@router.post("/download", status_code=201)
async def download(
    body: DownloadModelsRequest,
    library: Library,
    backend: Annotated[Backend, Depends(get_backend)],
) -> ModelsState:
    def prepare() -> None:
        settings = backend.processing
        if settings is not None and settings.prepare is not None:
            backend.capabilities.update(settings.prepare(library) or {})

    try:
        await backend.model_downloads.start(library.packages, prepare)
    except PackageExistsError:
        raise ApiError(
            409, "MODELS_ALREADY_INSTALLED", "Different face models are already installed."
        ) from None
    except (ModelDownloadError, ModelSourceError, PackageInstallError, OSError):
        raise ApiError(
            400, "MODEL_DOWNLOAD_FAILED", "The models could not be downloaded and verified."
        ) from None
    return _state(library)


@router.get("/download/progress")
async def download_progress(backend: Annotated[Backend, Depends(get_backend)]) -> DownloadProgress:
    progress = backend.model_downloads
    return DownloadProgress(
        phase=progress.phase,
        received_bytes=progress.received_bytes,
        total_bytes=model_download.SIZE,
    )


@router.post("/install", status_code=201)
async def install(
    body: InstallModelsRequest,
    library: Library,
    backend: Annotated[Backend, Depends(get_backend)],
) -> ModelsState:
    settings = backend.processing
    development = settings is not None and settings.profile is LibraryProfile.DEVELOPMENT

    def install_and_prepare() -> None:
        try:
            install_models(Path(body.path), library.packages, allow_fixture=development)
        except ModelSourceError as error:
            raise ApiError(400, "MODEL_SOURCE_INVALID", str(error)) from None
        except PackageExistsError:
            raise ApiError(
                409, "MODELS_ALREADY_INSTALLED", "Different face models are already installed."
            ) from None
        except PackageInstallError:
            raise ApiError(
                400, "MODEL_SOURCE_INVALID", "The models could not be installed from that source."
            ) from None
        if settings is not None and settings.prepare is not None:
            backend.capabilities.update(settings.prepare(library) or {})

    async with backend.model_downloads.installation_lock:
        task = asyncio.create_task(asyncio.to_thread(install_and_prepare))
        cancelled = False
        while True:
            try:
                await asyncio.shield(task)
                break
            except asyncio.CancelledError:
                if task.cancelled():
                    raise
                cancelled = True
        if backend.model_downloads.phase == "failed":
            backend.model_downloads.phase = "idle"
        if cancelled:
            raise asyncio.CancelledError
    return _state(library)

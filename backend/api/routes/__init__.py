"""The versioned application API: every router under `/api/v1` (API and Contracts section 3)."""

from fastapi import APIRouter

from backend.api.errors import ErrorEnvelope
from backend.api.routes import (
    cameras,
    corrections,
    face_search,
    faces_to_name,
    identity_changes,
    jobs,
    memory,
    network_roots,
    people,
    processing,
    recognition_mode,
    runtime_ffmpeg,
    runtime_models,
    search,
    sources,
)

api_router = APIRouter(
    prefix="/api/v1",
    responses={"default": {"model": ErrorEnvelope, "description": "The one error shape."}},
)
api_router.include_router(sources.router)
api_router.include_router(processing.router)
api_router.include_router(jobs.router)
api_router.include_router(memory.router)
api_router.include_router(people.router)
api_router.include_router(corrections.router)
api_router.include_router(faces_to_name.router)
api_router.include_router(identity_changes.router)
api_router.include_router(search.router)
api_router.include_router(face_search.router)
api_router.include_router(runtime_ffmpeg.router)
api_router.include_router(runtime_models.router)
api_router.include_router(cameras.router)
api_router.include_router(recognition_mode.router)
api_router.include_router(network_roots.router)

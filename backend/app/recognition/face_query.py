"""Face search: who might the faces in this picture be? A query, never an ingest (API and Contracts
section 12.2; search architecture sections 2 and 4; M5 step 5b; TST-056).

The picture is decoded, its faces are found and embedded under the *current* processing
configuration, and each face is looked up in the global index; SQLite then revalidates every
candidate and the policy's reasoner judges the shortlist, exactly as when an image is processed. All
of it happens in memory and in read-only transactions: no Source, Observation, Representation,
Identity, Evidence, job, run or file is made, so repeating a search cannot grow the library, and the
picture's bytes and vectors are dropped when the call returns.
"""

import uuid
from collections.abc import Callable
from contextlib import AbstractContextManager
from dataclasses import dataclass
from typing import Any, TypeVar

import numpy as np
from numpy.typing import NDArray
from sqlalchemy.orm import Session

from backend.app.processing.configuration import ProcessingRequestV1, resolve
from backend.app.processing.execute_job import (
    PerceptionPlanner,
    _frozen,
    _FrozenConfiguration,
    _Perception,
)
from backend.app.recognition.assessment import (
    INTERPRETATION,
    ObservationQuality,
    RecognitionService,
)
from backend.app.recognition.reasoner import IdentityReasoner, RecognitionDecision
from backend.app.runtime.package_store import RuntimePackageStore
from backend.app.runtime.perception_client import shared_image
from backend.app.runtime.worker_config import PerceptionPlan
from backend.infrastructure.db.unit_of_work import UnitOfWork
from backend.infrastructure.indexing.representation_index import RepresentationIndex
from backend.infrastructure.media.heic import HeicConverter
from backend.infrastructure.media.image import decode_image
from backend.ml.contracts.messages import Detection
from backend.ml.supervisor.lease import interactive

# A query belongs to no processing run; this is the id retrieval is told when it needs one (it only
# matters to a run-local pool, which a query does not have).
_NO_RUN = uuid.UUID(int=0)

# What `warm` looks at: eyes, nose and mouth where a face in the middle of the picture has them.
_BLANK = 640
_MADE_UP_FACE = Detection(
    0, 0, (0.3, 0.25, 0.7, 0.75), 1.0,
    ((0.4, 0.45), (0.6, 0.45), (0.5, 0.55), (0.42, 0.65), (0.58, 0.65)),
)  # fmt: skip

T = TypeVar("T")


@dataclass(frozen=True, slots=True)
class QueriedFace:
    index: int
    box: tuple[float, float, float, float]  # x0, y0, x1, y1, as fractions of the picture
    detection_score: float
    decision: RecognitionDecision


@dataclass(frozen=True, slots=True)
class FaceQueryResult:
    faces: tuple[QueriedFace, ...]  # empty is a successful "no face found"
    policy_version: str
    interpretation: str


class FaceQuery:
    def __init__(
        self,
        uow: UnitOfWork,
        *,
        packages: RuntimePackageStore,
        client_for: Callable[[PerceptionPlan], _Perception],
        global_index_for: Callable[[uuid.UUID], RepresentationIndex],
        exclusive: Callable[[], AbstractContextManager[object]],
        planner: PerceptionPlanner,
        request_for: Callable[[Session], dict[str, Any]],
        max_pixels: int,
        recognition_k: int,
        heic: HeicConverter | None = None,
    ) -> None:
        self._uow = uow
        self._packages = packages
        self._client_for = client_for
        self._global_index_for = global_index_for
        self._exclusive = exclusive
        self._planner = planner
        self._request_for = request_for
        self._max_pixels = max_pixels
        self._heic = heic
        self._recognition = RecognitionService(recognition_k)

    def warm(self) -> None:
        """Get ready for a first search, which is otherwise the one that waits for the worker to
        start and load both models: an empty picture, and a face made up in it, whose answers are
        dropped."""
        frozen, plan = self._uow.read(self._configure)
        client = self._client_for(plan)
        pixels = np.zeros((_BLANK, _BLANK, 3), dtype=np.uint8)
        with interactive(), shared_image(client, pixels):
            client.detect(pixels)
            client.represent(pixels, (_MADE_UP_FACE,))
        with self._exclusive():
            self._global_index_for(frozen.representation_space_id)

    def _configure(self, session: Session) -> tuple[_FrozenConfiguration, PerceptionPlan]:
        request = ProcessingRequestV1.parse(self._request_for(session))
        frozen = _frozen(resolve(session, request))
        plan = self._planner(
            session,
            self._packages,
            detector_component_version_id=frozen.detector_component_version_id,
            detector_model_export_id=frozen.detector_export_id,
            embedder_model_export_id=frozen.embedder_export_id,
            representation_space_id=frozen.representation_space_id,
            providers=frozen.providers,
        )
        return frozen, plan

    def search(
        self,
        image: bytes,
        present: Callable[[Session, FaceQueryResult], T],
        finish: Callable[[T, NDArray[np.uint8]], T] | None = None,
    ) -> T:
        """Answer for the picture. `present` builds the response from the result inside the very
        read transaction that validated the candidates, so a forget, delete or merge that commits
        later can never be mixed into an answer, and the index is opened under the coordinator's
        lock so no pass can publish or clean up the generation being loaded."""
        pixels = decode_image(image, max_pixels=self._max_pixels, heic=self._heic).pixels

        frozen, plan = self._uow.read(self._configure)
        client = self._client_for(plan)
        with interactive(), shared_image(client, pixels):  # a person is waiting: first (#175)
            detected = client.detect(pixels)
            represented = client.represent(pixels, detected.detections)
        policy = frozen.decision_policy
        if not detected.detections:
            empty = FaceQueryResult((), policy.version, INTERPRETATION)
            answer = self._uow.read(lambda session: present(session, empty))
            return answer if finish is None else finish(answer, pixels)
        space_id = frozen.representation_space_id

        def decide(session: Session) -> T:
            index = self._global_index_for(space_id)
            faces = []
            for detection, face in zip(detected.detections, represented.vectors, strict=True):
                assessment = self._recognition.assess(
                    session,
                    representation_space_id=space_id,
                    dimension=frozen.dimension,
                    vector=face.vector,
                    quality=ObservationQuality(detection.score),
                    global_index=index,
                    processing_run_id=_NO_RUN,
                )
                faces.append(
                    QueriedFace(
                        detection.detection_index,
                        detection.box,
                        detection.score,
                        IdentityReasoner(policy).decide(assessment),
                    )
                )
            return present(session, FaceQueryResult(tuple(faces), policy.version, INTERPRETATION))

        with self._exclusive():
            answer = self._uow.read(decide)
        return answer if finish is None else finish(answer, pixels)

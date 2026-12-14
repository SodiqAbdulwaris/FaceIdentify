"""A converged recognition assessment is a snapshot, not a backfill authorization."""

from pathlib import Path

import numpy as np
from sqlalchemy import select

from backend.app.identities.corrections import reassign_occurrence
from backend.app.memory.models import IndexOperation
from backend.app.recognition.assessment import (
    ObservationQuality,
    RecognitionAssessment,
    RecognitionService,
)
from backend.app.recognition.reasoner import DecisionPolicy, IdentityReasoner, RecognitionOutcome
from backend.app.runtime.recognition_mode import POLICIES, RecognitionMode
from backend.infrastructure.indexing.representation_index import RepresentationIndex
from tests.factories.models import ModelFactory, float32_vector


def test_correction_changes_fresh_assessment_but_not_an_earlier_proposal(
    build: ModelFactory, tmp_path: Path
) -> None:
    space = build.representation_space(dimension=4)
    run = build.run()
    original = build.identity()
    corrected = build.identity()
    observation = build.observation()
    vector = np.array([1.0, 0.0, 0.0, 0.0], dtype=np.float32)
    representation = build.representation(
        observation,
        representation_space_id=space.id,
        state="ACTIVE",
        ann_key=1,
        identity_id=original.id,
        vector=float32_vector([1.0, 0.0, 0.0, 0.0]),
    )
    occurrence = build.occurrence(observation, identity_id=original.id, state="ACTIVE")
    index = RepresentationIndex.empty(
        tmp_path / "index", representation_space_id=space.id, ndim=4, metric="cos"
    )
    index.add(1, vector)
    service = RecognitionService(k=2)
    preset = POLICIES[RecognitionMode.AUTOMATIC]
    reasoner = IdentityReasoner(
        DecisionPolicy(
            version=preset["version"],
            min_detection_score=preset["min_detection_score"],
            match_threshold=preset["match_threshold"],
            margin=preset["margin"],
            new_identity_ceiling=preset["new_identity_ceiling"],
        )
    )

    def assessment() -> RecognitionAssessment:
        return service.assess(
            build.session,
            representation_space_id=space.id,
            dimension=4,
            vector=vector,
            quality=ObservationQuality(0.9),
            global_index=index,
            processing_run_id=run.id,
        )

    before = assessment()
    first = reasoner.decide(before)
    assert before.complete
    assert before.groups[0].members[0].representation_id == representation.id
    assert first.outcome is RecognitionOutcome.MATCH_EXISTING
    assert first.identity_id == original.id
    operations_before = build.session.scalars(select(IndexOperation)).all()

    reassign_occurrence(
        build.session,
        occurrence.id,
        corrected.id,
        expected_identity_id=original.id,
        new_id=build.new_id,
        clock=build.clock,
    )

    after = assessment()
    fresh = reasoner.decide(after)
    assert representation.ann_key == 1
    assert build.session.scalars(select(IndexOperation)).all() == operations_before
    assert after.complete
    assert after.groups[0].members[0].representation_id == representation.id
    assert fresh.outcome is RecognitionOutcome.MATCH_EXISTING
    assert fresh.identity_id == corrected.id
    assert reasoner.decide(before).identity_id == original.id

import hashlib

import numpy as np
import pytest

from evaluation.face_pair_evaluation import ConfirmedFace, evaluate_pairs


def face(identity: str, photo: str, vector: list[float], space: str = "one") -> ConfirmedFace:
    return ConfirmedFace(
        identity,
        hashlib.sha256(photo.encode()).digest(),
        space,
        np.asarray(vector, dtype=np.float32),
    )


def test_pair_evaluation_splits_people_and_photos_and_reports_errors() -> None:
    faces = [
        face(identity, f"{identity}-{photo}", vector)
        for identity, vector in {
            "a": [1.0, 0.0, 0.0, 0.0],
            "b": [0.0, 1.0, 0.0, 0.0],
            "c": [0.0, 0.0, 1.0, 0.0],
            "d": [0.0, 0.0, 0.0, 1.0],
        }.items()
        for photo in (1, 2)
    ]
    result = evaluate_pairs(faces, 0.8)
    assert result["status"] == "diagnostic"
    assert result["eligible_for_policy_promotion"] is False
    splits = result["splits"]
    assert isinstance(splits, dict)
    for name in ("selection", "holdout"):
        assert splits[name]["identities"] == 2
        assert splits[name]["same_person_pairs"] == 2
        assert splits[name]["different_person_pairs"] == 4
        assert splits[name]["false_matches"] == 0
        assert splits[name]["missed_matches"] == 0
    assert "not a probability" in str(result["score"])


def test_pair_evaluation_reports_nonzero_error_rates_in_both_splits() -> None:
    faces = [
        face(identity, f"{identity}-{photo}", vector)
        for identity in ("a", "b", "c", "d")
        for photo, vector in ((1, [1.0, 0.0]), (2, [0.0, 1.0]))
    ]

    result = evaluate_pairs(faces, 0.8)

    assert result["status"] == "diagnostic"
    assert result["eligible_for_policy_promotion"] is False
    splits = result["splits"]
    assert isinstance(splits, dict)
    for name in ("selection", "holdout"):
        assert splits[name]["identities"] == 2
        assert splits[name]["same_person_pairs"] == 2
        assert splits[name]["different_person_pairs"] == 4
        assert splits[name]["missed_matches"] == 2
        assert splits[name]["false_matches"] == 2
        assert splits[name]["false_nonmatch_rate"] == 1.0
        assert splits[name]["false_match_rate"] == 0.5


def test_shared_photos_are_never_split_and_may_make_evaluation_impossible() -> None:
    faces = [
        face("a", "group", [1, 0]),
        face("b", "group", [0, 1]),
        face("b", "group2", [0, 1]),
        face("c", "group2", [1, 0]),
    ]
    result = evaluate_pairs(faces, 0.8)
    assert result == {"status": "insufficient", "reason": "cannot split identities and photos"}


def test_insufficient_pairs_and_incompatible_data_are_not_calibration() -> None:
    result = evaluate_pairs([face("a", "a", [1, 0]), face("b", "b", [0, 1])], 0.8)
    assert result["status"] == "insufficient"
    assert evaluate_pairs([face("a", "a", [1, 0]), face("b", "b", [0, 1], "two")], 0.8) == {
        "status": "insufficient",
        "reason": "multiple representation spaces",
    }
    with pytest.raises(ValueError, match="threshold"):
        evaluate_pairs([], float("nan"))
    with pytest.raises(ValueError, match="finite unit"):
        evaluate_pairs([face("a", "a", [2, 0])], 0.8)

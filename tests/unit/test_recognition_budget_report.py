import pytest

from evaluation.recognition_budget_report import evaluate, zero_error_upper_bound


def test_reports_distinct_search_and_attachment_denominators() -> None:
    result = evaluate(
        [
            {"trial": "1", "truth": "known", "expected": "a", "status": "answer", "answer": "a"},
            {"trial": "2", "truth": "known", "expected": "a", "status": "no_face"},
            {"trial": "3", "truth": "known", "expected": "a", "status": "answer", "answer": "b"},
            {"trial": "4", "truth": "unknown", "status": "review"},
            {"trial": "5", "truth": "unknown", "status": "no_face"},
            {"trial": "6", "truth": "unsure", "status": "answer", "answer": "b"},
        ],
        [{"trial": "a", "verdict": "correct"}, {"trial": "b", "verdict": "unsure"}],
    )
    assert result["counts"]["known_missed"] == 2
    assert result["counts"]["known_wrong_answer"] == 1
    assert result["counts"]["unknown_searches"] == 2
    assert result["counts"]["unsure_searches_excluded"] == 1
    assert result["known_miss_rate"] == pytest.approx(2 / 3)
    assert result["wrong_attachment_rate"] == 0
    assert result["unknown_zero_error_upper_95"] == pytest.approx(1 - 0.05**0.5)
    assert result["eligible_for_policy_promotion"] is False


def test_unknown_auto_answer_is_error_but_suggestion_is_not() -> None:
    result = evaluate(
        [
            {"trial": "1", "truth": "unknown", "status": "answer", "answer": "a"},
            {"trial": "2", "truth": "unknown", "status": "review"},
        ],
        [],
    )
    assert result["unknown_false_answer_rate"] == 0.5
    assert result["unknown_zero_error_upper_95"] is None
    assert result["wrong_attachment_rate"] is None
    assert zero_error_upper_bound(0, 3000) == pytest.approx(0.000998079)


def test_wrong_attachment_and_unusable_detection_remain_distinct() -> None:
    result = evaluate(
        [{"trial": "s", "truth": "known", "expected": "a", "status": "detection_unusable"}],
        [{"trial": "a", "verdict": "wrong"}, {"trial": "b", "verdict": "correct"}],
    )
    assert result["counts"]["known_detection_unusable"] == 1
    assert result["known_miss_rate"] == 1
    assert result["wrong_attachment_rate"] == 0.5
    assert result["attachment_zero_error_upper_95"] is None


def test_rejects_duplicate_or_contradictory_trials() -> None:
    row = {"trial": "x", "truth": "known", "expected": "a", "status": "review"}
    with pytest.raises(ValueError, match="unique"):
        evaluate([row, row], [])
    with pytest.raises(ValueError, match="automatic answers"):
        evaluate([{**row, "answer": "a"}], [])
    with pytest.raises(ValueError, match="expected identity"):
        evaluate([{"trial": "y", "truth": "unknown", "expected": "a", "status": "review"}], [])

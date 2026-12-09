"""Aggregate reviewed search and import outcomes without promoting a recognition policy."""

import json
import math
from collections import Counter
from pathlib import Path
from typing import Any


def zero_error_upper_bound(errors: int, total: int) -> float | None:
    """One-sided 95% exact bound for zero errors, assuming independent identical trials."""
    if errors < 0 or total < 0 or errors > total:
        raise ValueError("invalid error count")
    if total == 0 or errors != 0:
        return None
    return -math.expm1(math.log(0.05) / total)


def evaluate(searches: list[dict[str, Any]], attachments: list[dict[str, Any]]) -> dict[str, Any]:
    """Count caller-labelled outcomes; labels and independent sessions are not verified here."""
    if not isinstance(searches, list) or not isinstance(attachments, list):
        raise ValueError("searches and attachments must be lists")
    counts: Counter[str] = Counter()
    seen: set[str] = set()
    for row in searches:
        if not isinstance(row, dict):
            raise ValueError("search rows must be objects")
        trial = row.get("trial")
        truth, status = row.get("truth"), row.get("status")
        expected, answer = row.get("expected"), row.get("answer")
        if not isinstance(trial, str) or not trial or trial in seen:
            raise ValueError("search trials require unique nonempty identifiers")
        seen.add(trial)
        if not isinstance(truth, str) or truth not in {"known", "unknown", "unsure"}:
            raise ValueError("invalid search truth")
        if not isinstance(status, str) or status not in {
            "answer",
            "review",
            "no_face",
            "detection_unusable",
            "no_answer",
        }:
            raise ValueError("invalid search status")
        if (status == "answer" and (not isinstance(answer, str) or not answer)) or (
            status != "answer" and answer is not None
        ):
            raise ValueError("automatic answers require exactly one identity")
        if truth == "known" and (not isinstance(expected, str) or not expected):
            raise ValueError("known searches require an expected identity")
        if truth != "known" and expected is not None:
            raise ValueError("only known searches can have an expected identity")
        if truth == "unsure":
            counts["unsure_searches_excluded"] += 1
            continue
        counts[f"{truth}_searches"] += 1
        counts[f"{truth}_{status}"] += 1
        if truth == "known":
            correct = status == "answer" and answer == expected
            counts["known_correct"] += correct
            counts["known_missed"] += not correct
            counts["known_wrong_answer"] += status == "answer" and not correct
        else:
            counts["unknown_false_answer"] += status == "answer"

    seen.clear()
    for row in attachments:
        if not isinstance(row, dict):
            raise ValueError("attachment rows must be objects")
        trial, verdict = row.get("trial"), row.get("verdict")
        if not isinstance(trial, str) or not trial or trial in seen:
            raise ValueError("attachment trials require unique nonempty identifiers")
        seen.add(trial)
        if not isinstance(verdict, str) or verdict not in {"correct", "wrong", "unsure"}:
            raise ValueError("invalid attachment verdict")
        if verdict == "unsure":
            counts["unsure_attachments_excluded"] += 1
            continue
        counts["evaluated_attachments"] += 1
        counts["wrong_attachments"] += verdict == "wrong"

    unknown_total = counts["unknown_searches"]
    attachment_total = counts["evaluated_attachments"]
    known_total = counts["known_searches"]
    return {
        "status": "diagnostic",
        "eligible_for_policy_promotion": False,
        "counts": dict(counts),
        "unknown_false_answer_rate": counts["unknown_false_answer"] / unknown_total
        if unknown_total
        else None,
        "unknown_zero_error_upper_95": zero_error_upper_bound(
            counts["unknown_false_answer"], unknown_total
        ),
        "wrong_attachment_rate": counts["wrong_attachments"] / attachment_total
        if attachment_total
        else None,
        "attachment_zero_error_upper_95": zero_error_upper_bound(
            counts["wrong_attachments"], attachment_total
        ),
        "known_miss_rate": counts["known_missed"] / known_total if known_total else None,
        "limitations": [
            "Caller labels, provenance, session separation and population are not verified.",
            "Report one fixed provider and policy at a time; the caller must verify both.",
            "Zero-error bounds assume independent, identically distributed trials.",
            "Nonzero-error confidence bounds are not calculated; no policy can be promoted.",
            "Suggestions, new identities and attachment outcomes require separate review.",
        ],
    }


def main() -> None:
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path, help="local JSON with searches and attachments")
    args = parser.parse_args()
    data = json.loads(args.input.read_text(encoding="utf-8-sig"))
    print(json.dumps(evaluate(data["searches"], data["attachments"]), indent=2))


if __name__ == "__main__":
    main()

"""The arithmetic and selection rules of the assisted-recognition gate script (M5 step 8)."""

import argparse
import hashlib
import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock

import pytest

from evaluation import assisted_recognition_gate
from evaluation.assisted_recognition_gate import (
    EXCLUSION_RULES,
    MINIMUM_ENROLLED,
    choose_people,
    enrol,
    exclusions,
    faces_of,
    load_pool,
    load_provenance,
    metrics,
    open_set,
    partition_people,
    per_identity,
    pick_hard_negatives,
    pool_candidates,
    positive_seconds,
    query_exclusion,
    ranking,
    skip_reason,
    subject,
    wilson,
)


def face(width: float, height: float) -> dict[str, dict[str, float]]:
    return {"bounding_box": {"x": 0, "y": 0, "width": width, "height": height}}


def query(person: str, offered: list[str] | None, *, eligible: bool = True) -> dict[str, object]:
    return {
        "person": person,
        "eligible": eligible,
        "offered": None if offered is None else [{"person": p, "similarity": 0.5} for p in offered],
    }


def test_a_subject_is_the_only_face_or_one_clearly_larger_than_the_rest() -> None:
    assert subject([], "bounding_box") is None
    only = face(0.2, 0.2)
    assert subject([only], "bounding_box") is only
    big, small = face(0.4, 0.4), face(0.3, 0.3)  # 0.16 against 0.09: not 2.5 times
    assert subject([big, small], "bounding_box") is None
    assert subject([face(0.5, 0.5), face(0.2, 0.2)], "bounding_box") is not None


def test_recall_and_reciprocal_rank_count_only_eligible_queries_with_a_subject() -> None:
    results = [
        query("a", ["a", "b"]),  # rank 1
        query("b", ["a", "b"]),  # rank 2
        query("c", ["a", "b"]),  # not offered
        query("d", None),  # no subject face: left out
        query("e", ["e"], eligible=False),  # too few enrolled photographs: left out
    ]

    found = metrics(results)

    assert found["queries"] == 3
    assert found["recall_at_1"] == 0.333
    assert found["recall_at_5"] == 0.667
    assert found["mrr"] == 0.5
    assert found["ineligible_or_no_subject"] == 2


def test_no_eligible_query_gives_no_numbers() -> None:
    found = metrics([query("a", None)])

    assert (found["queries"], found["recall_at_1"], found["mrr"]) == (0, None, None)


def test_the_people_offered_for_the_subject_face_come_best_first() -> None:
    answer = {
        "faces": [
            {
                **face(0.5, 0.5),
                "possible_people": [
                    {"identity": {"person": {"display_name": "Ada"}}, "similarity": 0.81234},
                    {"identity": {"person": None}, "similarity": 0.4},
                ],
            }
        ]
    }

    assert ranking(answer) == [
        {"person": "Ada", "similarity": 0.81234},  # (full precision)
        {"person": None, "similarity": 0.4},
    ]
    assert ranking({"faces": []}) is None


def test_people_are_chosen_by_a_stable_order_and_hold_out_a_quarter_of_their_photographs(
    tmp_path: Path,
) -> None:
    manifest: dict[str, list[dict[str, str]]] = {}
    for name, count in (("Ada", 8), ("Bob", 5), ("Cy", 2)):
        (tmp_path / name).mkdir()
        manifest[name] = []
        for index in range(count):
            file = f"{name}/{index:02}.jpg"
            (tmp_path / file).write_bytes(file.encode())  # (every picture different)
            manifest[name].append({"file": file})
    (tmp_path / "Bob" / "04.jpg").unlink()  # listed but missing: not counted

    chosen = choose_people(json.loads(json.dumps(manifest)), tmp_path, count=5, minimum=4)

    assert sorted(p["name"] for p in chosen) == ["Ada", "Bob"]  # Cy has too few
    by_name = {p["name"]: p for p in chosen}
    assert (len(by_name["Ada"]["enrol"]), len(by_name["Ada"]["query"])) == (6, 2)
    assert (len(by_name["Bob"]["enrol"]), len(by_name["Bob"]["query"])) == (3, 1)
    assert choose_people(manifest, tmp_path, count=5, minimum=4) == chosen


def test_a_picture_is_used_once_even_when_listed_twice_or_copied_under_another_name(
    tmp_path: Path,
) -> None:
    (tmp_path / "Ada").mkdir()
    entries = []
    for index in range(8):
        file = f"Ada/{index:02}.jpg"
        (tmp_path / file).write_bytes(
            f"picture {index % 6}".encode()
        )  # 00 and 06 are the same bytes
        entries.append({"file": file})
    entries.append({"file": "Ada/00.jpg"})  # listed twice

    [ada] = choose_people({"Ada": entries}, tmp_path, count=1, minimum=4)

    used = [path.read_bytes() for path in ada["enrol"] + ada["query"]]
    assert len(used) == len(set(used)) == 6  # six distinct pictures
    assert not set(ada["enrol"]) & set(ada["query"])  # nothing is on both sides


def test_a_listed_file_outside_the_dataset_is_refused(tmp_path: Path) -> None:
    dataset = tmp_path / "set"
    dataset.mkdir()
    (tmp_path / "elsewhere.jpg").write_bytes(b"x")

    with pytest.raises(SystemExit, match="outside the dataset folder"):
        choose_people({"Ada": [{"file": "../elsewhere.jpg"}]}, dataset, count=1, minimum=1)


async def test_placed_and_unplaced_faces_are_both_considered() -> None:
    class Gate:
        async def get(self, path: str) -> dict[str, list[dict[str, object]]]:
            box = {"x": 0, "y": 0, "width": 0.5, "height": 0.5}
            if path.endswith("unresolved-faces"):
                return {"items": [{"bounding_box": box, "representation_id": "r1"}]}
            return {
                "items": [
                    {
                        "id": "o1",
                        "identity_id": "i1",
                        "representative_observation": {"bounding_box": box},
                    },
                    {"id": "o2", "identity_id": "i2", "representative_observation": None},
                ]
            }

    faces = await faces_of(Gate(), "s1")  # type: ignore[arg-type]

    assert [f["representation_id"] for f in faces] == ["r1", None]
    assert [f["occurrence"] and f["occurrence"]["id"] for f in faces] == [None, "o1"]


def test_a_verified_photograph_that_changed_or_vanished_stops_the_run(tmp_path: Path) -> None:
    (tmp_path / "Ada").mkdir()
    for index in range(5):
        (tmp_path / "Ada" / f"{index}.jpg").write_bytes(f"photo {index}".encode())
    good = hashlib.sha256(b"photo 0").hexdigest()
    entries = [
        {"file": f"Ada/{i}.jpg", "sha256": hashlib.sha256(f"photo {i}".encode()).hexdigest()}
        for i in range(5)
    ]
    assert choose_people({"Ada": entries}, tmp_path, count=1, minimum=4)  # as verified

    changed = [{**entries[0], "sha256": "0" * 64}, *entries[1:]]
    with pytest.raises(SystemExit, match="changed after it was verified"):
        choose_people({"Ada": changed}, tmp_path, count=1, minimum=4)

    (tmp_path / "Ada" / "0.jpg").unlink()
    with pytest.raises(SystemExit, match="verified but is missing"):
        choose_people(
            {"Ada": [{"file": "Ada/0.jpg", "sha256": good}, *entries[1:]]},
            tmp_path,
            count=1,
            minimum=4,
        )


@pytest.mark.parametrize("schema", [1, 2])
@pytest.mark.parametrize("digest_fields", [{}, {"sha256": None}, {"sha256": ""}, {"sha256": 0}])
@pytest.mark.parametrize("photo_exists", [False, True])
async def test_verified_manifest_requires_a_digest_before_preparing_the_library(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    schema: int,
    digest_fields: dict[str, object],
    photo_exists: bool,
) -> None:
    dataset = tmp_path / "dataset"
    dataset.mkdir()
    if photo_exists:
        (dataset / "a.jpg").write_bytes(b"synthetic photo")
    entry: dict[str, object] = {"file": "a.jpg", "face": {"box": [0.1, 0.1, 0.5, 0.5]}}
    entry.update(digest_fields)
    manifest = dataset / "verified.json"
    manifest.write_text(
        json.dumps(
            {"kind": "verified-manifest", "schema_version": schema, "people": {"A": [entry]}}
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(assisted_recognition_gate, "DATASETS_ROOT", tmp_path.resolve())
    workdir = tmp_path / "work"
    args = argparse.Namespace(
        dataset=dataset,
        workdir=workdir,
        report=tmp_path / "report.json",
        manifest=manifest,
        local_state_root=tmp_path / "models",
    )

    with pytest.raises(SystemExit, match="a.jpg has no verified digest"):
        await assisted_recognition_gate.main_async(args)

    assert not workdir.exists()


@pytest.mark.parametrize("schema", [1, 2])
@pytest.mark.parametrize("duplicate_path", ["a.jpg", "copy.jpg"])
@pytest.mark.parametrize("invalid_digest", [None, "0" * 64])
async def test_verified_duplicate_entries_are_checked_before_library_setup(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    schema: int,
    duplicate_path: str,
    invalid_digest: str | None,
) -> None:
    dataset = tmp_path / "dataset"
    dataset.mkdir()
    contents = b"synthetic photo"
    (dataset / "a.jpg").write_bytes(contents)
    (dataset / duplicate_path).write_bytes(contents)
    duplicate: dict[str, object] = {"file": duplicate_path}
    if invalid_digest is not None:
        duplicate["sha256"] = invalid_digest
    manifest = dataset / "verified.json"
    manifest.write_text(
        json.dumps(
            {
                "kind": "verified-manifest",
                "schema_version": schema,
                "people": {
                    "A": [
                        {"file": "a.jpg", "sha256": hashlib.sha256(contents).hexdigest()},
                        duplicate,
                    ]
                },
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(assisted_recognition_gate, "DATASETS_ROOT", tmp_path.resolve())
    workdir = tmp_path / "work"
    report = tmp_path / "report.json"
    args = argparse.Namespace(
        dataset=dataset,
        workdir=workdir,
        report=report,
        manifest=manifest,
        local_state_root=tmp_path / "models",
    )

    message = (
        "has no verified digest" if invalid_digest is None else "changed after it was verified"
    )
    with pytest.raises(SystemExit, match=message):
        await assisted_recognition_gate.main_async(args)

    assert not workdir.exists()
    assert not report.exists()


@pytest.mark.parametrize("schema", [1, 2])
async def test_verified_manifest_rejects_missing_photo_before_preparing_the_library(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, schema: int
) -> None:
    dataset = tmp_path / "dataset"
    dataset.mkdir()
    manifest = dataset / "verified.json"
    manifest.write_text(
        json.dumps(
            {
                "kind": "verified-manifest",
                "schema_version": schema,
                "people": {"A": [{"file": "a.jpg", "sha256": hashlib.sha256(b"a").hexdigest()}]},
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(assisted_recognition_gate, "DATASETS_ROOT", tmp_path.resolve())
    workdir = tmp_path / "work"
    args = argparse.Namespace(
        dataset=dataset,
        workdir=workdir,
        report=tmp_path / "report.json",
        manifest=manifest,
        local_state_root=tmp_path / "models",
    )

    with pytest.raises(SystemExit, match="a.jpg was verified but is missing"):
        await assisted_recognition_gate.main_async(args)

    assert not workdir.exists()


def test_verified_digest_is_required_only_for_verified_manifests(tmp_path: Path) -> None:
    photo = tmp_path / "a.jpg"
    photo.write_bytes(b"synthetic photo")
    digest = hashlib.sha256(photo.read_bytes()).hexdigest()
    with_face = {"file": "a.jpg", "sha256": digest, "face": {"box": [0.1, 0.1, 0.5, 0.5]}}

    [person] = choose_people({"A": [with_face]}, tmp_path, 1, 1, verified=True)
    assert person["selected"][photo.resolve()] == [0.1, 0.1, 0.5, 0.5]
    assert choose_people({"A": [{"file": "a.jpg"}]}, tmp_path, 1, 1)
    assert choose_people({"A": [{"file": "missing.jpg"}]}, tmp_path, 1, 1) == []


@pytest.mark.parametrize("kind", ["declared_verified", "ordinary", "ordinary_with_provenance"])
async def test_gate_reports_input_claims_without_asserting_review(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, kind: str
) -> None:
    dataset = tmp_path / "dataset"
    dataset.mkdir()
    photo = dataset / "a.jpg"
    photo.write_bytes(b"synthetic photo")
    entry = {"file": photo.name, "sha256": hashlib.sha256(photo.read_bytes()).hexdigest()}
    people = {"A": [entry]}
    manifest: dict[str, Any] = people
    if kind == "declared_verified":
        manifest = {"kind": "verified-manifest", "schema_version": 2, "people": people}
    if kind == "ordinary_with_provenance":
        (dataset / "PROVENANCE.json").write_text(
            json.dumps({"schema_version": 1, "dataset": "example", "labels_by": "supplier"}),
            encoding="utf-8",
        )
    manifest_path = dataset / "input.json"
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    state = tmp_path / "state"
    (state / "runtime" / "packages").mkdir(parents=True)
    (state / "policies").mkdir()
    report_path = tmp_path / "report.json"
    args = argparse.Namespace(
        dataset=dataset,
        workdir=tmp_path / "work",
        report=report_path,
        manifest=manifest_path,
        local_state_root=state,
        hard_negatives=0,
        people=1,
        minimum_photographs=1,
        unknown=0,
        run_timeout=1,
    )
    monkeypatch.setattr(assisted_recognition_gate, "DATASETS_ROOT", tmp_path.resolve())

    class Response:
        def json(self) -> dict[str, object]:
            return {}

    class FakeGate:
        client = AsyncMock()

        async def counts(self) -> dict[str, int]:
            return {}

        async def get(self, path: str, **kwargs: object) -> dict[str, object]:
            return {"results": {"people": ["A"]}}

    fake = FakeGate()
    fake.client.get.return_value = Response()

    @asynccontextmanager
    async def running(*args: object) -> AsyncIterator[FakeGate]:
        yield fake

    async def fake_enrol(
        gate: object, people: object, log: dict[str, Any], timeout: object
    ) -> dict[str, Any]:
        log["enrolment"] = {"excluded_photographs": [], "people": {}, "planned": {}}
        return {}

    partial: list[dict[str, Any]] = []

    async def fake_workflow(*args: object) -> dict[str, bool]:
        partial.append(json.loads(report_path.read_text(encoding="utf-8")))
        return {"synthetic": True}

    monkeypatch.setattr(assisted_recognition_gate, "running", running)
    monkeypatch.setattr(assisted_recognition_gate, "enrol", fake_enrol)
    monkeypatch.setattr(assisted_recognition_gate, "run_queries", AsyncMock(return_value=[]))
    monkeypatch.setattr(assisted_recognition_gate, "workflow", fake_workflow)

    assert await assisted_recognition_gate.main_async(args) == 0
    report = json.loads(report_path.read_text(encoding="utf-8"))
    assert partial[0]["partial"] is True
    assert partial[0]["what"] == report["what"]
    assert partial[0]["label_caveat"] == report["label_caveat"]
    caveat = report["label_caveat"]
    if kind == "declared_verified":
        expected_what = (
            "TST-057A assisted recognition and the M5 real-world gate "
            "(input declares verified-manifest kind)"
        )
        assert partial[0]["what"] == expected_what
        assert report["what"] == expected_what
        assert "during preflight" in caveat
        assert "declared version against 1 and 2, that people is a mapping" in caveat
        assert "each listed photograph's digest" in caveat
        assert "did not validate the complete manifest schema" in caveat
        assert "independently establish human review or the exporter" in caveat
        assert "Later reads may use changed photograph bytes" in caveat
    elif kind == "ordinary_with_provenance":
        assert "supplier (example)" in caveat
        assert "claims were not independently verified" in caveat
    else:
        assert "source was not established" in caveat


def person(name: str, enrol: int, query: int = 1) -> dict[str, object]:
    return {
        "name": name,
        "enrol": [Path(f"{name}/{i}.jpg") for i in range(enrol)],
        "query": [Path(f"{name}/q{i}.jpg") for i in range(query)],
    }


def test_unknown_people_are_never_enrolled_and_all_their_photographs_are_queries() -> None:
    everyone = [person("A", 5), person("B", 1), person("C", 6), person("D", 2, 0)]

    people = partition_people(everyone, known_count=5, minimum=5, unknown_count=2)

    known = [p for p in people if not p.get("unknown")]
    unknown = [p for p in people if p.get("unknown")]
    assert [p["name"] for p in known] == ["A", "C"]  # 6 or 7 photographs
    assert [p["name"] for p in unknown] == ["B", "D"]  # the rest, whatever they have
    assert all(p["enrol"] == [] for p in unknown)
    assert [len(p["query"]) for p in unknown] == [2, 2]
    assert partition_people(everyone, known_count=5, minimum=5, unknown_count=0) == [
        everyone[0],
        everyone[2],
    ]


def ranked(
    person: str,
    offered: list[tuple[str | None, float]],
    *,
    unknown: bool = False,
    status: str = "POSSIBLE_PEOPLE",
) -> dict[str, object]:
    return {
        "person": person,
        "unknown": unknown,
        "eligible": not unknown,
        "offered": [{"person": n, "similarity": s} for n, s in offered],
        "status": status,
    }


def test_the_open_set_counts_strangers_accepted_at_each_cutoff_apart_from_known_people() -> None:
    results = [
        ranked("A", [("A", 0.80), ("B", 0.40)]),  # a known person, right
        ranked("A", [("B", 0.55), ("A", 0.50)]),  # a known person, wrong first
        ranked("Z", [("A", 0.60)], unknown=True),  # a stranger resembling A
        ranked("Z", [("B", 0.35)], unknown=True),
        ranked("Y", [], unknown=True, status="UNKNOWN"),  # a stranger nobody resembles
    ]

    found = open_set(results)

    assert (found["unknown_queries"], found["known_queries"]) == (3, 2)
    assert found["unknown_with_no_candidate"] == 1
    by = {row["cutoff"]: row for row in found["by_cutoff"]}
    assert by[0.5]["unknown_false_accepts"] == 1  # only the 0.60 stranger
    assert by[0.5]["known_accepted_correct"] == 1
    assert by[0.5]["known_accepted_wrong"] == 1
    assert by[0.7]["unknown_false_accepts"] == 0
    assert by[0.7]["known_accepted_correct"] == 1
    assert by[0.3]["unknown_false_accepts"] == 2
    assert found["policy"] == {
        "identity_answers_for_unknown_people": 0,
        "possible_people_offered_for_unknown_people": 2,
        "unknown_status_for_unknown_people": 1,
    }
    assert found["unknown_people"] == ["Y", "Z"]


def test_per_identity_retrieval_counts_first_place_and_top_five() -> None:
    results = [
        ranked("A", [("A", 0.9)]),
        ranked("A", [("B", 0.9), ("A", 0.8)]),
        ranked("B", [("A", 0.9)]),
        ranked("Z", [("A", 0.9)], unknown=True),
    ]

    table = per_identity(results)

    assert table == {
        "A": {"queries": 2, "recall_at_1": 1, "recall_at_5": 2},
        "B": {"queries": 1, "recall_at_1": 0, "recall_at_5": 0},
    }


def test_the_wilson_interval_is_between_zero_and_one_and_wider_for_fewer_queries() -> None:
    interval = wilson(0, 18)
    assert interval == [0.0, 0.176]
    few, many = wilson(5, 10), wilson(50, 100)
    assert few is not None
    assert many is not None
    assert few[1] - few[0] > many[1] - many[0]
    assert wilson(0, 0) is None  # nothing observed: no interval, not a zero-width one


def test_a_score_just_under_a_cutoff_is_not_accepted_and_the_median_is_exact() -> None:
    results = [
        ranked("Z", [("A", 0.29996)], unknown=True),  # would round up to 0.30
        ranked("Z", [("A", 0.20)], unknown=True),
        ranked("Y", [], unknown=True, status="UNKNOWN"),
        {"person": "X", "unknown": True, "eligible": False, "offered": None, "status": None},
    ]

    found = open_set(results)

    by = {row["cutoff"]: row for row in found["by_cutoff"]}
    assert by[0.3]["unknown_false_accepts"] == 0
    assert found["unknown_top1_similarity"]["median"] == pytest.approx(0.249980)  # of two scores
    assert found["unknown_queries_attempted"] == 4
    assert found["unknown_queries_without_a_subject_face"] == 1
    assert found["unknown_queries"] == 3


def test_provenance_is_checked_before_a_library_is_built(tmp_path: Path) -> None:
    path = tmp_path / "PROVENANCE.json"
    assert load_provenance(path) is None  # none: a Commons set

    path.write_text(
        json.dumps({"schema_version": 1, "dataset": "LFW", "labels_by": "its creators"})
    )
    assert load_provenance(path) == {
        "schema_version": 1,
        "dataset": "LFW",
        "labels_by": "its creators",
    }

    for bad in (
        '{"schema_version": 1}',
        "{}",
        "[]",
        "not json",
        '{"schema_version": 2, "dataset": "x", "labels_by": "y"}',
    ):
        path.write_text(bad)
        with pytest.raises(SystemExit, match="not a valid provenance"):
            load_provenance(path)


def test_a_wait_must_be_a_finite_number_above_zero() -> None:
    import argparse

    assert positive_seconds("3600") == 3600.0
    for bad in ("0", "-5", "nan", "inf", "soon"):
        with pytest.raises(argparse.ArgumentTypeError):
            positive_seconds(bad)


def test_hard_negatives_are_the_closest_ranked_candidates_in_a_stable_order() -> None:
    scored = [("Far", 0.10), ("Near", 0.40), ("NoFace", None), ("Close", 0.30), ("Tie", 0.30)]
    assert pick_hard_negatives(scored, 1) == ["Near"]
    two = pick_hard_negatives(scored, 3)
    assert two[0] == "Near"
    assert set(two[1:]) == {"Close", "Tie"}  # NoFace cannot be ranked
    assert pick_hard_negatives(list(reversed(scored)), 3) == two  # listing order never matters
    assert "NoFace" not in pick_hard_negatives(scored, 10)


def test_a_pool_person_selects_on_one_picture_and_is_scored_on_the_others(tmp_path: Path) -> None:
    def pictures(name: str, *contents: bytes) -> dict[str, object]:
        paths = []
        for i, content in enumerate(contents):
            path = tmp_path / f"{name}-{i}.jpg"
            path.write_bytes(content)
            paths.append(path)
        return {"name": name, "enrol": paths[1:], "query": paths[:1]}

    shared = b"a picture also in the main dataset"
    pool = [
        pictures("Tom_Hanks", b"t0", b"t1"),  # the same name as an enrolled person
        pictures("Stranger", b"s0", b"s1", b"s2"),
        pictures("Alias", shared, b"a1", b"a2"),  # one shared picture: the same person, out
        pictures("Single", b"only one"),
    ]
    taken = {hashlib.sha256(shared).hexdigest()}
    kept, dropped = pool_candidates(pool, ["Tom Hanks", "Emma Stone"], taken)
    assert dropped == {
        "same_name": ["Tom_Hanks"],
        "shared_a_picture": ["Alias"],
        "too_few_pictures": 1,
    }
    (stranger,) = kept
    assert stranger["name"] == "Stranger"
    assert stranger["select"] == tmp_path / "Stranger-0.jpg"
    assert stranger["score"] == [tmp_path / "Stranger-1.jpg", tmp_path / "Stranger-2.jpg"]
    assert stranger["select"] not in stranger["score"]


@pytest.mark.parametrize("alias_first", [True, False])
def test_a_pool_alias_is_left_out_whatever_order_the_pool_lists_people_in(
    tmp_path: Path, alias_first: bool
) -> None:
    pool = tmp_path / "pool"
    shared = b"a picture also in the main dataset"
    pictures = {
        "Holder": [shared, b"h1"],
        "Alias": [shared, b"a1", b"a2"],  # keeps two other pictures if the shared one is taken
        "Stranger": [b"s0", b"s1"],
    }
    order = ["Alias", "Holder", "Stranger"] if alias_first else ["Holder", "Alias", "Stranger"]
    manifest: dict[str, list[dict[str, str]]] = {}
    for name in order:
        (pool / name).mkdir(parents=True)
        manifest[name] = []
        for i, content in enumerate(pictures[name]):
            (pool / name / f"{i}.jpg").write_bytes(content)
            manifest[name].append({"file": f"{name}/{i}.jpg"})
    (pool / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")

    kept, dropped = load_pool(pool, ["Someone Else"], {hashlib.sha256(shared).hexdigest()})
    assert [c["name"] for c in kept] == ["Stranger"]
    assert sorted(dropped["shared_a_picture"]) == ["Alias", "Holder"]


def test_two_pool_people_sharing_a_picture_are_both_left_out(tmp_path: Path) -> None:
    def person(name: str, *contents: bytes) -> dict[str, object]:
        paths = []
        for i, content in enumerate(contents):
            path = tmp_path / f"{name}-{i}.jpg"
            path.write_bytes(content)
            paths.append(path)
        return {"name": name, "enrol": paths[1:], "query": paths[:1]}

    pool = [
        person("One", b"same", b"o1"),
        person("Two", b"same", b"t1"),
        person("Three", b"x", b"y"),
    ]
    kept, dropped = pool_candidates(pool, [], set())
    assert [c["name"] for c in kept] == ["Three"]
    assert dropped["shared_a_picture"] == ["One", "Two"]


def asked(
    person: str,
    file: str,
    *,
    faces: int = 1,
    offered: list[str] | None = None,
    eligible: bool = True,
    unknown: bool = False,
    hard_negative: bool = False,
) -> dict[str, object]:
    """One query result as `run_queries` records it."""
    return {
        "person": person,
        "file": file,
        "unknown": unknown,
        "hard_negative": hard_negative,
        "eligible": eligible,
        "faces": faces,
        "offered": None if offered is None else [{"person": p, "similarity": 0.5} for p in offered],
        "status": None,
    }


def test_an_enrolment_photograph_is_left_out_for_the_first_rule_it_meets() -> None:
    crowd = [face(0.4, 0.4), face(0.3, 0.3)]  # no face 2.5 times larger than the other

    assert skip_reason([face(0.2, 0.2)], "COMPLETED") is None
    assert skip_reason([face(0.5, 0.5), face(0.2, 0.2)], "COMPLETED") is None
    assert skip_reason([], "COMPLETED") == "no_face"
    assert skip_reason(crowd, "COMPLETED") == "no_subject"
    assert skip_reason([], "FAILED") == "processing_failed"  # not blamed on the detector
    assert skip_reason([face(0.2, 0.2)], "CANCELLED") == "processing_failed"


def test_a_query_is_left_out_for_too_few_enrolled_faces_before_its_own_faces_count() -> None:
    assert query_exclusion(asked("a", "1.jpg", offered=["a"])) is None
    assert query_exclusion(asked("a", "1.jpg", offered=[])) is None  # evaluated, nobody offered
    assert query_exclusion(asked("a", "1.jpg", faces=0)) == "no_face"
    assert query_exclusion(asked("a", "1.jpg", faces=3)) == "no_subject"
    cascade = asked("b", "1.jpg", faces=0, eligible=False)
    assert query_exclusion(cascade) == "too_few_enrolled_faces"
    # a stranger is never enrolled, so `eligible` says nothing about them: only their faces count
    assert query_exclusion(asked("z", "1.jpg", offered=["a"], eligible=False, unknown=True)) is None
    stranger = asked("z", "2.jpg", faces=2, eligible=False, unknown=True)
    assert query_exclusion(stranger) == "no_subject"


def test_the_report_lists_every_exclusion_by_rule_including_the_enrolment_cascade() -> None:
    excluded = [
        {"person": "B", "file": "b1.jpg", "rule": "no_subject"},  # B keeps one face: the cascade
        {"person": "A", "file": "a3.jpg", "rule": "no_face"},
        {"person": "A", "file": "a4.jpg", "rule": "processing_failed"},
    ]
    enrolled = {"A": 2, "B": 1, "C": 1, "Z": 0}
    planned = {"A": 4, "B": 2, "C": 1, "Z": 0}  # C had one photograph set aside, by selection
    results = [
        asked("A", "a8.jpg", offered=["A"]),
        asked("A", "a9.jpg", faces=2),  # ambiguous subject
        asked("B", "b9.jpg", offered=["A"], eligible=False),  # the cascade
        asked("C", "c9.jpg", offered=["C"], eligible=False),  # too few by selection
        asked("Z", "z1.jpg", offered=["A"], eligible=False, unknown=True),
        asked("Z", "z2.jpg", faces=0, eligible=False, unknown=True),
        asked("H", "h1.jpg", faces=4, eligible=False, unknown=True, hard_negative=True),
    ]

    found = exclusions(excluded, enrolled, planned, results)

    assert found["rules"] == EXCLUSION_RULES
    assert "ambiguous subject" in found["rules"]["no_subject"]
    assert str(MINIMUM_ENROLLED) in found["rules"]["too_few_enrolled_faces"]
    assert found["enrolment_photographs"] == {  # listed in rule order, each once
        "processing_failed": [{"person": "A", "file": "a4.jpg"}],
        "no_face": [{"person": "A", "file": "a3.jpg"}],
        "no_subject": [{"person": "B", "file": "b1.jpg"}],
    }
    assert list(found["enrolment_photographs"]) == ["processing_failed", "no_face", "no_subject"]
    assert found["people_with_too_few_enrolled_faces"] == [
        {
            "person": "B",
            "planned_enrolment_photographs": 2,
            "enrolled_faces": 1,
            "cause": "exclusions",
        },
        {
            "person": "C",
            "planned_enrolment_photographs": 1,
            "enrolled_faces": 1,
            "cause": "selection",
        },
    ]
    assert found["known_queries"] == {
        "no_subject": [{"person": "A", "file": "a9.jpg"}],
        "too_few_enrolled_faces": [
            {"person": "B", "file": "b9.jpg"},
            {"person": "C", "file": "c9.jpg"},
        ],
    }
    assert found["stranger_queries"] == {
        "no_face": [{"person": "Z", "file": "z2.jpg", "hard_negative": False}],
        "no_subject": [{"person": "H", "file": "h1.jpg", "hard_negative": True}],
    }
    assert found["counts"] == {
        "enrolment_photographs": {"processing_failed": 1, "no_face": 1, "no_subject": 1},
        "people_with_too_few_enrolled_faces": 2,
        "known_queries": {"no_subject": 1, "too_few_enrolled_faces": 2},
        "stranger_queries": {"no_face": 1, "no_subject": 1},
    }
    # the known queries listed are exactly the ones the retrieval totals leave out
    assert (
        sum(found["counts"]["known_queries"].values())
        == (metrics(results)["ineligible_or_no_subject"])
    )


def test_nothing_left_out_gives_empty_lists_not_missing_keys() -> None:
    found = exclusions([], {"A": 3}, {"A": 3}, [asked("A", "a9.jpg", offered=["A"])])

    assert found["enrolment_photographs"] == {}
    assert found["people_with_too_few_enrolled_faces"] == []
    assert found["known_queries"] == found["stranger_queries"] == {}
    assert found["counts"]["people_with_too_few_enrolled_faces"] == 0


async def test_enrolment_records_each_photograph_it_leaves_out_and_why() -> None:
    def box(size: float) -> dict[str, float]:
        return {"x": 0, "y": 0, "width": size, "height": size}

    unplaced = {  # source -> faces nobody has placed
        "s-ok": [box(0.5)],
        "s-none": [],
        "s-crowd": [box(0.4), box(0.3)],
        "s-failed": [],
        "s-failedface": [box(0.5)],  # a failed run that still shows a subject: enrolled as before
    }

    class Gate:
        def __init__(self) -> None:
            self.sources: list[str] = []

        async def post(self, path: str, body: dict[str, object] | None = None) -> dict[str, str]:
            if path == "/sources/import":
                source = "s-" + Path(str(body and body["path"])).stem
                self.sources.append(source)
                return {"id": source}
            if path.endswith("/process"):
                return {"id": "run-" + path.split("/")[2]}
            if path.endswith("/resolve"):
                return {"identity_id": "i1", "id": "o-" + path.split("/")[2]}
            return {"id": "p1"}  # /people

        async def get(self, path: str) -> dict[str, object]:
            if path.startswith("/processing-runs/"):
                failed = path.endswith(("s-failed", "s-failedface"))
                return {"state": "FAILED" if failed else "COMPLETED"}
            source = path.split("/")[2]
            if path.endswith("unresolved-faces"):
                items = [
                    {"bounding_box": b, "representation_id": f"r-{source}"}
                    for b in unplaced[source]
                ]
                return {"items": items}
            return {"items": []}

    log: dict[str, object] = {}
    files = [Path(f"{stem}.jpg") for stem in ("ok", "none", "crowd", "failed", "failedface")]

    enrolled = await enrol(Gate(), [{"name": "Ada", "enrol": files}], log)  # type: ignore[arg-type]

    assert enrolled["Ada"]["faces"] == 2
    assert [p.name for p in enrolled["Ada"]["photos"]] == ["ok.jpg", "failedface.jpg"]
    enrolment = log["enrolment"]
    assert isinstance(enrolment, dict)
    assert enrolment["excluded_photographs"] == [
        {"person": "Ada", "file": "none.jpg", "rule": "no_face"},
        {"person": "Ada", "file": "crowd.jpg", "rule": "no_subject"},
        {"person": "Ada", "file": "failed.jpg", "rule": "processing_failed"},
    ]
    assert enrolment["skipped_photographs"] == {
        "processing_failed": 1,
        "no_face": 1,
        "no_subject": 1,
        "annotation_mismatch": 0,
    }
    assert enrolment["planned"] == {"Ada": 5}


def at(x: float, y: float, width: float, height: float) -> dict[str, dict[str, float]]:
    return {"bounding_box": {"x": x, "y": y, "width": width, "height": height}}


# --- the reviewer's selected face (issue 181) ---------------------------------------------------


def test_a_selected_face_is_the_detected_face_that_corresponds_by_geometry() -> None:
    big, small = at(0.0, 0.0, 0.5, 0.5), at(0.6, 0.6, 0.1, 0.1)
    near_small = [0.61, 0.6, 0.71, 0.7]  # a little off the detected box: still that face

    assert subject([big, small], "bounding_box", near_small) is small  # not the larger face
    assert subject([small, big], "bounding_box", near_small) is small  # whatever the order
    assert subject([big, small], "bounding_box", [0.0, 0.0, 0.5, 0.5]) is big


def test_a_selected_face_with_no_corresponding_detection_is_never_replaced_by_another() -> None:
    only = at(0.0, 0.0, 0.5, 0.5)
    # the only face, and the largest, but not the face the reviewer selected
    assert subject([only], "bounding_box", [0.6, 0.6, 0.9, 0.9]) is None
    assert subject([], "bounding_box", [0.6, 0.6, 0.9, 0.9]) is None
    # two faces equally close to the selection: ambiguous, so none
    twins = [at(0.0, 0.0, 0.4, 0.4), at(0.05, 0.0, 0.4, 0.4)]
    assert subject(twins, "bounding_box", [0.025, 0.0, 0.425, 0.4]) is None


def test_a_selected_face_without_a_match_is_left_out_under_its_own_rule() -> None:
    faces = [at(0.0, 0.0, 0.5, 0.5)]
    far = [0.6, 0.6, 0.9, 0.9]

    assert skip_reason(faces, "COMPLETED", far) == "annotation_mismatch"
    assert skip_reason([], "COMPLETED", far) == "annotation_mismatch"
    assert skip_reason(faces, "COMPLETED", [0.0, 0.0, 0.5, 0.5]) is None
    assert skip_reason(faces, "FAILED", far) == "processing_failed"  # (a failed run comes first)
    assert skip_reason([], "COMPLETED") == "no_face"  # without a selection: as it always was
    assert "annotation_mismatch" in EXCLUSION_RULES
    mismatch = {"person": "A", "eligible": True, "faces": 3, "offered": None, "selected_face": True}
    assert query_exclusion(mismatch) == "annotation_mismatch"
    assert query_exclusion({**mismatch, "selected_face": False}) == "no_subject"  # unchanged
    assert query_exclusion({**mismatch, "faces": 0, "selected_face": False}) == "no_face"


def test_the_report_names_a_mismatch_among_the_exclusions() -> None:
    result = {
        "person": "Ada",
        "file": "x.jpg",
        "eligible": True,
        "faces": 2,
        "offered": None,
        "selected_face": True,
    }

    found = exclusions([], {"Ada": 3}, {"Ada": 3}, [result])

    assert found["counts"]["known_queries"] == {"annotation_mismatch": 1}
    assert found["known_queries"]["annotation_mismatch"] == [{"person": "Ada", "file": "x.jpg"}]


def test_the_people_offered_are_those_of_the_selected_face_not_the_largest() -> None:
    def person(name: str, similarity: float) -> dict[str, object]:
        return {"identity": {"person": {"display_name": name}}, "similarity": similarity}

    large = {**at(0.0, 0.0, 0.5, 0.5), "status": "MATCHED", "possible_people": [person("Big", 0.9)]}
    small = {**at(0.6, 0.6, 0.1, 0.1), "status": "MATCHED", "possible_people": []}
    answer = {"faces": [large, small], "selected": [0.6, 0.6, 0.7, 0.7]}

    assert ranking(answer) == []  # the selected face's (nobody offered), not "no subject"
    assert ranking({**answer, "selected": None}) == [{"person": "Big", "similarity": 0.9}]
    assert ranking({**answer, "selected": [0.8, 0.0, 0.9, 0.1]}) is None  # no face there


def test_a_verified_manifest_carries_the_selected_face_to_enrolment_and_queries(
    tmp_path: Path,
) -> None:
    assert not hasattr(assisted_recognition_gate, "MARKS")  # (nothing module-wide to go stale)
    (tmp_path / "Ada").mkdir()
    entries: list[dict[str, object]] = []
    for index in range(4):
        (tmp_path / "Ada" / f"{index}.jpg").write_bytes(bytes([index]))
        entries.append({"file": f"Ada/{index}.jpg"})
    entries[3]["face"] = {"box": [0.6, 0.6, 0.7, 0.7]}
    entries[0]["face"] = {"box": [0.1, 0.1, 0.5, 0.5]}

    [ada] = choose_people({"Ada": entries}, tmp_path, count=1, minimum=4)
    again = choose_people({"Ada": entries[:2]}, tmp_path, count=1, minimum=1)

    first, last = (tmp_path / "Ada" / "0.jpg").resolve(), (tmp_path / "Ada" / "3.jpg").resolve()
    assert ada["selected"] == {first: [0.1, 0.1, 0.5, 0.5], last: [0.6, 0.6, 0.7, 0.7]}
    assert last in ada["query"]  # the selection travels with the photograph into the queries
    assert again[0]["selected"] == {first: [0.1, 0.1, 0.5, 0.5]}  # and belongs to this call only
    unknown = partition_people([ada], known_count=0, minimum=1, unknown_count=1)
    assert unknown[0]["selected"] == ada["selected"]


@pytest.mark.parametrize(
    "face",
    [{"box": [0.5, 0.5, 0.2, 0.2]}, {"box": [0, 0, 2, 2]}, {"box": "x"}, {}, {"box": None}],
)
def test_an_invalid_selected_face_stops_the_run(tmp_path: Path, face: dict[str, object]) -> None:
    (tmp_path / "a.jpg").write_bytes(b"a")

    with pytest.raises(SystemExit, match="invalid selected face"):
        choose_people({"Ada": [{"file": "a.jpg", "face": face}]}, tmp_path, 1, 1)


@pytest.mark.asyncio
async def test_enrolment_leaves_out_a_photograph_whose_selected_face_was_not_found() -> None:
    boxes = {"hit": [0.0, 0.0, 0.5, 0.5], "miss": [0.6, 0.6, 0.9, 0.9]}

    class Gate:
        async def post(self, path: str, body: dict[str, object] | None = None) -> dict[str, str]:
            if path == "/sources/import":
                return {"id": "s-" + Path(str(body and body["path"])).stem}
            if path.endswith("/process"):
                return {"id": "run-" + path.split("/")[2]}
            return {"identity_id": "i1", "id": "p1"}

        async def get(self, path: str) -> dict[str, object]:
            if path.startswith("/processing-runs/"):
                return {"state": "COMPLETED"}
            if path.endswith("unresolved-faces"):
                box = {"x": 0, "y": 0, "width": 0.5, "height": 0.5}
                return {"items": [{"bounding_box": box, "representation_id": "r"}]}
            return {"items": []}

    files = [Path("hit.jpg"), Path("miss.jpg")]
    log: dict[str, object] = {}
    person = {"name": "Ada", "enrol": files, "selected": {f: boxes[f.stem] for f in files}}

    enrolled = await enrol(Gate(), [person], log)  # type: ignore[arg-type]

    assert enrolled["Ada"]["faces"] == 1
    enrolment = log["enrolment"]
    assert isinstance(enrolment, dict)
    assert enrolment["excluded_photographs"] == [
        {"person": "Ada", "file": "miss.jpg", "rule": "annotation_mismatch"}
    ]
    assert enrolment["skipped_photographs"]["annotation_mismatch"] == 1  # (the lone face stays out)


async def test_enrolment_keeps_selected_occurrences_after_resolution_and_reassignment() -> None:
    selected = [0.6, 0.6, 0.7, 0.7]
    files = [Path("unplaced.jpg"), Path("placed.jpg")]
    big = {"x": 0.0, "y": 0.0, "width": 0.5, "height": 0.5}
    small = {"x": 0.6, "y": 0.6, "width": 0.1, "height": 0.1}

    class Gate:
        def __init__(self) -> None:
            self.posts: list[tuple[str, dict[str, object] | None]] = []

        async def post(self, path: str, body: dict[str, object] | None = None) -> dict[str, str]:
            self.posts.append((path, body))
            if path == "/sources/import":
                return {"id": Path(str(body and body["path"])).stem}
            if path.endswith("/process"):
                return {"id": path.split("/")[2]}
            if path.endswith("/resolve"):
                return {"id": "resolved-subject", "identity_id": "identity"}
            if path == "/people":
                return {"id": "person"}
            return {}

        async def get(self, path: str) -> dict[str, object]:
            if path.startswith("/processing-runs/"):
                return {"state": "COMPLETED"}
            if path == "/sources/unplaced/unresolved-faces":
                return {
                    "items": [
                        {"bounding_box": big, "representation_id": "decoy"},
                        {"bounding_box": small, "representation_id": "subject"},
                    ]
                }
            if path == "/sources/placed/occurrences":
                return {
                    "items": [
                        {
                            "id": "decoy-occ",
                            "identity_id": "other",
                            "representative_observation": {"bounding_box": big},
                        },
                        {
                            "id": "placed-subject",
                            "identity_id": "other",
                            "representative_observation": {"bounding_box": small},
                        },
                    ]
                }
            return {"items": []}

    gate = Gate()
    person = {"name": "Ada", "enrol": files, "selected": {f: selected for f in files}}
    enrolled = await enrol(gate, [person], {})  # type: ignore[arg-type]

    assert enrolled["Ada"]["sources"] == ["unplaced", "placed"]
    assert enrolled["Ada"]["photos"] == files
    assert enrolled["Ada"]["occurrences"] == ["resolved-subject", "placed-subject"]
    assert ("/representations/subject/resolve", {"identity_id": None}) in gate.posts
    assert (
        "/occurrences/placed-subject/reassign",
        {"expected_identity_id": "other", "identity_id": "identity"},
    ) in gate.posts


@pytest.mark.parametrize("mode", ["selected", "mismatch", "legacy"])
async def test_workflow_uses_enrolled_subject_and_requires_a_subject_after_forget(
    mode: str,
) -> None:
    big_box = {"x": 0.0, "y": 0.0, "width": 0.5, "height": 0.5}
    small_box = {"x": 0.6, "y": 0.6, "width": 0.1, "height": 0.1}
    selected = [0.6, 0.6, 0.7, 0.7]
    query_box = [0.8, 0.0, 0.9, 0.1] if mode == "mismatch" else selected
    first_photo, query_photo = Path("first.jpg"), Path("query.jpg")

    def offered(name: str, score: float) -> dict[str, object]:
        return {"identity": {"person": {"display_name": name}}, "similarity": score}

    class Response:
        status_code = 404

        def __init__(self, faces: list[dict[str, object]]) -> None:
            self.faces = faces

        def raise_for_status(self) -> None:
            pass

        def json(self) -> dict[str, object]:
            return {"faces": self.faces}

    class Client:
        async def post(self, path: str, json: dict[str, object]) -> Response:
            if json["path"] == str(first_photo):
                large: dict[str, object] = {
                    "bounding_box": big_box,
                    "possible_people": [offered("Wrong", 1.0)],
                }
                small: dict[str, object] = {
                    "bounding_box": small_box,
                    "possible_people": [offered("Ada", 1.0)],
                }
                if mode == "legacy":
                    large["possible_people"] = [offered("Ada", 1.0)]
                return Response([large, small])
            large = {"bounding_box": big_box, "possible_people": [offered("Bob", 1.0)]}
            small = {"bounding_box": small_box, "possible_people": []}
            if mode == "legacy":
                large["possible_people"] = []
            return Response([large, small])

        async def get(self, path: str) -> Response:
            return Response([])

    class Gate:
        def __init__(self) -> None:
            self.client = Client()
            self.split_body: dict[str, object] | None = None
            self.restored = False

        async def get(self, path: str, **kwargs: object) -> dict[str, object]:
            if path == "/search":
                if kwargs.get("q") == "bob":
                    return {
                        "results": {
                            "people": [{"display_name": "Bob", "biometric_memory_forgotten": True}],
                            "occurrences": [],
                        }
                    }
                occurrences = [1] if kwargs.get("recycled") == "include" or self.restored else []
                return {
                    "results": {"people": [{"display_name": "Ada"}], "occurrences": occurrences}
                }
            if path == "/identities/a":
                return {"revision": 1, "occurrence_count": 3}
            raise AssertionError(f"unexpected get: {path}")

        async def post(self, path: str, body: dict[str, object] | None = None) -> dict[str, object]:
            if path.endswith("/restore"):
                self.restored = True
            if path.endswith("/split"):
                self.split_body = body
                return {"id": "detached", "revision": 1}
            return {}

        async def delete(self, path: str) -> None:
            pass

    people = [
        {"name": "Ada", "selected": {} if mode == "legacy" else {first_photo: selected}},
        {
            "name": "Bob",
            "query": [query_photo],
            "selected": {} if mode == "legacy" else {query_photo: query_box},
        },
    ]
    enrolled = {
        "Ada": {
            "faces": 3,
            "sources": ["s1", "s2", "s3"],
            "photos": [first_photo],
            "occurrences": ["o1", "selected-occurrence", "o3"],
            "identity_id": "a",
            "person_id": "pa",
        },
        "Bob": {
            "faces": 3,
            "sources": ["b1", "b2", "b3"],
            "photos": [],
            "occurrences": ["b-o1", "b-o2", "b-o3"],
            "identity_id": "b",
            "person_id": "pb",
        },
    }
    gate = Gate()

    checks = await assisted_recognition_gate.workflow(gate, people, enrolled, {})  # type: ignore[arg-type]

    assert checks["recycled_image_still_recognises_the_person"] is True
    assert checks["forgotten_person_is_not_recognised"] is (mode != "mismatch")
    assert gate.split_body == {"occurrence_ids": ["selected-occurrence"], "expected_revision": 1}


def test_two_manifests_in_sequence_never_share_a_selected_face(tmp_path: Path) -> None:
    (tmp_path / "Ada").mkdir()
    (tmp_path / "Ada" / "0.jpg").write_bytes(b"a")
    selected = {"file": "Ada/0.jpg", "face": {"box": [0.1, 0.1, 0.5, 0.5]}}

    first = choose_people({"Ada": [selected]}, tmp_path, count=1, minimum=1)
    second = choose_people({"Ada": [{"file": "Ada/0.jpg"}]}, tmp_path, count=1, minimum=1)

    assert first[0]["selected"] != {}
    assert second[0]["selected"] == {}  # the same photograph, a manifest without a face

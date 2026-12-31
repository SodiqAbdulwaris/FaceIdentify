"""The Faces to name screen: the unplaced faces of every visible picture, put in groups of
lookalikes on screen, and many of them named in one all-or-nothing change (B1 to B6).

Nothing here is saved by reading. A group is only a suggestion; naming goes through
`resolve_representation`, so each face keeps the history that naming it alone leaves.
"""

import time
import uuid
from dataclasses import dataclass, field
from typing import Any

import numpy as np
import pytest
from sqlalchemy import func, select, update

from backend.api.routes import faces_to_name
from backend.app.identities.models import (
    Evidence,
    EvidenceCandidate,
    EvidenceRepresentation,
    Identity,
)
from backend.app.memory.models import Observation, Occurrence, Representation
from backend.app.people.models import Person
from backend.app.processing.models import ExecutionSegment, ProcessingRun
from backend.app.recognition import known_people
from backend.app.sources.models import Source
from backend.infrastructure.db.engine import Base
from tests.factories.models import ModelFactory, float32_vector
from tests.fixtures.api import Api, error
from tests.fixtures.deterministic import SeededUUIDs

URL = "/api/v1/faces-to-name"
NAME = f"{URL}/name"
IGNORE = f"{URL}/ignore"

ALICE = [1.0, 0.0, 0.0, 0.0]
BOB = [0.0, 1.0, 0.0, 0.0]
CARA = [0.0, 0.0, 1.0, 0.0]


@dataclass
class Scene:
    api: Api
    new_id: SeededUUIDs
    space: uuid.UUID | None = None
    supports: dict[uuid.UUID, uuid.UUID] = field(default_factory=dict)  # identity -> its face
    next_key: int = 1

    def add(
        self,
        vector: list[float],
        *,
        source: uuid.UUID | None = None,
        suggested: uuid.UUID | None = None,
        score: float = 0.6,
        also: tuple[tuple[uuid.UUID, float], ...] = (),  # weaker candidates, best first
        observation: str = "ACTIVE",
        representation: str = "ACTIVE",
        abstained: bool = True,
        source_fields: dict[str, Any] | None = None,
        at_ms: int | None = None,  # when in a video it was seen
        score_seen: float | None = None,  # how sure the detector was
        points: list[list[float]] | None = None,  # eyes, nose and mouth corners
    ) -> uuid.UUID:
        """One face recognition declined to place; returns its representation id."""
        assert self.api.backend.library is not None
        with self.api.backend.library.session_factory() as session:
            build = ModelFactory(session, self.api.clock, self.new_id)
            if self.space is None:
                self.space = build.representation_space().id
            if source is None:
                source = build.source(**(source_fields or {})).id
            run = session.scalar(select(ProcessingRun).where(ProcessingRun.source_id == source))
            run = run or build.run(source_id=source)
            # a picture's faces share one run and segment, and number their observations
            segment = session.scalar(
                select(ExecutionSegment.id).where(ExecutionSegment.processing_run_id == run.id)
            )
            earlier = session.scalar(
                select(func.count())
                .select_from(Observation)
                .where(Observation.processing_run_id == run.id)
            )
            seen = build.observation(
                run,
                state=observation,
                sequence_in_run=earlier,
                timestamp_ms=at_ms,
                landmarks_json=None if points is None else {"points": points},
                quality_json=None if score_seen is None else {"detection_score": score_seen},
                frame_index=None if at_ms is None else at_ms // 40,
                **({"execution_segment_id": segment} if segment else {}),
            )
            face = build.representation(
                seen,
                state=representation,
                ann_key=self.next_key,
                identity_id=None,
                representation_space_id=self.space,
                vector=float32_vector(vector),
            )
            self.next_key += 1
            if abstained:
                abstention = build.evidence(kind="RECOGNITION_ABSTAINED", source_id=source)
                build.add(
                    EvidenceRepresentation(
                        evidence_id=abstention.id, representation_id=face.id, role="SUBJECT"
                    )
                )
                ranked = ((suggested, score), *also) if suggested is not None else ()
                for rank, (who, similarity) in enumerate(ranked):
                    support = self.support(build, who, vector, similarity)
                    build.add(
                        EvidenceCandidate(
                            evidence_id=abstention.id, rank=rank, identity_id=who,
                            raw_similarity=similarity, decision="CANDIDATE",
                            details_json={"members": [
                                {"representation_id": str(support), "similarity": similarity}
                            ]},
                        )
                    )  # fmt: skip
            session.commit()
            return face.id

    def support(
        self, build: ModelFactory, identity: uuid.UUID, near: list[float], similarity: float
    ) -> uuid.UUID:
        """A face of `identity`, this alike to the face `near` it (and hardly less to faces like
        that one: what differs is in the fourth number, which the unplaced faces do not use)."""
        if identity not in self.supports:
            run = build.run()
            seen = build.observation(run, state="SUPERSEDED")
            self.supports[identity] = build.representation(
                seen,
                state="ACTIVE",
                ann_key=self.next_key,
                identity_id=identity,
                representation_space_id=self.space,
                vector=self.alike(near, similarity),
            ).id
            self.next_key += 1
        return self.supports[identity]

    @staticmethod
    def alike(near: list[float], similarity: float) -> bytes:
        x, y, z, _ = np.array(near) / np.linalg.norm(near) * similarity
        return float32_vector([x, y, z, (1 - similarity**2) ** 0.5])

    def person(self, name: str = "Alice") -> uuid.UUID:
        """A named identity in the library; returns the identity id."""
        assert self.api.backend.library is not None
        with self.api.backend.library.session_factory() as session:
            build = ModelFactory(session, self.api.clock, self.new_id)
            identity = build.identity()
            build.association(identity_id=identity.id, person_id=build.person(display_name=name).id)
            session.commit()
            return identity.id

    def source(self, **fields: Any) -> uuid.UUID:
        assert self.api.backend.library is not None
        with self.api.backend.library.session_factory() as session:
            source = ModelFactory(session, self.api.clock, self.new_id).source(**fields).id
            session.commit()
            return source


def scene(api: Api, new_id: SeededUUIDs) -> Scene:
    return Scene(api, new_id)


def dump(api: Api) -> dict[str, list[str]]:
    """Every row of every table, to compare a library before and after."""
    assert api.backend.library is not None
    with api.backend.library.session_factory() as session:
        return {
            table.name: sorted(repr(row) for row in session.execute(select(table)).all())
            for table in Base.metadata.sorted_tables
        }


async def read(api: Api, **query: int | str) -> dict[str, Any]:
    response = await api.client.get(URL, params=query)
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


def shown(body: dict[str, Any]) -> list[list[str]]:
    return [[f["representation_id"] for f in g["faces"]] for g in body["groups"]]


# --- B1: which faces are listed ---------------------------------------------------------------


async def test_the_unplaced_faces_of_visible_pictures_are_listed(
    api: Api, new_id: SeededUUIDs
) -> None:
    s = scene(api, new_id)
    on_screen = [s.add(ALICE), s.add(BOB)]
    s.add(CARA, source_fields={"state": "RECYCLED"})
    s.add(CARA, source_fields={"state": "DELETED"})
    s.add(CARA, source_fields={"state": "DELETING"})
    s.add(CARA, source_fields={"kind": "CAMERA", "original_artifact_id": None}, at_ms=0)
    s.add(CARA, source_fields={"kind": "VIDEO", "state": "RECYCLED"}, at_ms=0)
    s.add(CARA, observation="SUPERSEDED")
    s.add(CARA, representation="SUPERSEDED")

    body = await read(api)

    listed = [f for g in body["groups"] for f in g["faces"]]
    assert sorted(f["representation_id"] for f in listed) == sorted(map(str, on_screen))
    assert body["total_faces"] == 2
    face = listed[0]
    assert set(face) >= {"representation_id", "source_id", "bounding_box", "similarity"}


async def test_video_faces_are_listed_with_their_own_picture_and_named_with_their_time(
    api: Api, new_id: SeededUUIDs
) -> None:
    s = scene(api, new_id)
    video = s.source(kind="VIDEO")
    faces = [s.add(ALICE, source=video, at_ms=ms) for ms in (0, 1520)]
    picture = s.add(ALICE)

    [group] = (await read(api))["groups"]

    crops = {f["representation_id"]: f["face_crop"] for f in group["faces"]}
    assert set(crops) == {str(f) for f in (*faces, picture)}
    assert crops[str(picture)] is None  # (the screen cuts it out of the picture)
    assert crops[str(faces[0])]["url"].startswith(f"/api/v1/sources/{video}/faces/")

    named = await api.client.post(
        NAME, json={"representation_ids": list(crops), "new_person_name": "Alice"}
    )

    assert named.status_code == 200, named.text
    shown_in = (await api.client.get(f"/api/v1/sources/{video}/occurrences")).json()["items"]
    assert sorted(o["start_ms"] for o in shown_in) == [0, 1520]
    assert (await read(api))["groups"] == []


async def test_a_long_video_does_not_push_the_pictures_out(
    api: Api, new_id: SeededUUIDs, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(faces_to_name, "MAX_FACES", 2)
    s = scene(api, new_id)
    video = s.source(kind="VIDEO")
    for ms in (0, 520, 1000):
        s.add(ALICE, source=video, at_ms=ms)
    picture = s.add(BOB)

    body = await read(api)

    assert (body["total_faces"], body["grouped_faces"]) == (4, 2)
    assert [str(picture)] in shown(body)


async def test_a_face_that_is_placed_is_not_listed(api: Api, new_id: SeededUUIDs) -> None:
    s = scene(api, new_id)
    alice = s.add(ALICE, suggested=s.person())
    first = (await read(api))["groups"][0]["faces"][0]["representation_id"]
    assert first == str(alice)

    placed = await api.client.post(
        NAME, json={"representation_ids": [str(alice)], "new_person_name": "Cara"}
    )

    assert placed.status_code == 200, placed.text
    assert (await read(api))["groups"] == []


async def test_nothing_to_name_is_an_empty_screen(api: Api) -> None:
    assert await read(api) == {
        "total_faces": 0,
        "grouped_faces": 0,
        "unclear_faces": 0,
        "ignored_faces": 0,
        "total_groups": 0,
        "groups": [],
    }


# --- B2: the groups ---------------------------------------------------------------------------


async def test_lookalikes_are_grouped_and_a_stranger_stands_alone(
    api: Api, new_id: SeededUUIDs
) -> None:
    s = scene(api, new_id)
    a1, a2, a3 = s.add(ALICE), s.add([0.99, 0.05, 0.0, 0.0]), s.add([0.98, 0.0, 0.1, 0.0])
    b = s.add(BOB)

    body = await read(api)

    assert [set(g) for g in shown(body)] == [{str(a1), str(a2), str(a3)}, {str(b)}]
    assert body["total_groups"] == 2


async def test_two_faces_of_one_picture_are_never_in_one_group(
    api: Api, new_id: SeededUUIDs
) -> None:
    s = scene(api, new_id)
    picture = s.source()
    s.add(ALICE, source=picture)
    s.add(ALICE, source=picture)
    s.add(ALICE)

    for group in (await read(api))["groups"]:
        sources = [f["source_id"] for f in group["faces"]]
        assert len(set(sources)) == len(sources)


ADA_LIKE = [1.0, 0.1, 0.0, 0.0]


def stranger(s: Scene, count: int, **hints: Any) -> list[uuid.UUID]:
    """`count` faces of one person, from `count` pictures, alike by at least 0.78 pairwise."""
    return [s.add([1.0, 0.05 * n, 0.0, 0.0], **hints) for n in range(count)]


async def test_weak_suggestions_do_not_split_one_person_into_groups(
    api: Api, new_id: SeededUUIDs
) -> None:
    s = scene(api, new_id)
    # an abstention keeps every candidate it considered, however weak: each face "resembles"
    # someone else a little
    faces = [s.add([1.0, 0.05 * n, 0.0, 0.0], suggested=s.person(), score=0.2) for n in range(10)]

    body = await read(api)

    assert [len(g) for g in shown(body)] == [10]
    assert sorted(shown(body)[0]) == sorted(map(str, faces))
    assert body["groups"][0]["suggested"] is None  # nobody the faces hardly resemble
    assert [f["similarity"] for f in body["groups"][0]["faces"]] == [None] * 10
    assert [f["clear"] for f in body["groups"][0]["faces"]] == [False] * 10


def vector(n: int) -> list[float]:
    return [1.0, 0.05 * n, 0.0, 0.0]


def suggested_for(body: dict[str, Any]) -> list[str | None]:
    return [(g["suggested"] or {}).get("identity_id") for g in body["groups"]]


async def test_a_group_is_suggested_the_person_its_faces_clearly_resemble(
    api: Api, new_id: SeededUUIDs
) -> None:
    s = scene(api, new_id)
    ada = s.person("Ada")  # 0.60, a lead of 0.40: what automatic matching calls clear
    s.add(ALICE, suggested=ada, score=0.6, also=((s.person(), 0.2),))
    s.add(vector(2))

    [group] = (await read(api))["groups"]

    assert group["suggested"]["identity_id"] == str(ada)
    assert group["suggested"]["person"]["display_name"] == "Ada"
    assert sorted(round(f["similarity"], 2) for f in group["faces"]) == [0.6, 0.6]
    # the screen needs to know which faces the suggestion rests on, to keep applying the half rule
    assert [f["clear"] for f in group["faces"]] == [True, True]


async def test_naming_one_group_offers_that_person_for_their_other_groups(
    api: Api, new_id: SeededUUIDs
) -> None:
    s = scene(api, new_id)  # (0.50 alike: under the 0.55 a group needs, over the 0.45 of a match)
    first, other = s.add([1.0, 0.0, 0.0, 0.0]), s.add([0.5, 0.75**0.5, 0.0, 0.0])
    s.add(CARA), s.add(CARA)
    assert suggested_for(await read(api)) == [None, None, None]

    named = await api.client.post(
        NAME, json={"representation_ids": [str(first)], "new_person_name": "Alice"}
    )

    after = await read(api)  # (hers comes first, though the other group is bigger)
    assert suggested_for(after) == [named.json()["identity_id"], None]
    assert shown(after)[0] == [str(other)]


async def test_people_are_compared_whatever_their_number_of_faces(
    api: Api, new_id: SeededUUIDs, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(known_people, "AT_A_TIME", 2)  # (one person's faces span two readings)
    s = scene(api, new_id)
    faces = [s.add(v) for v in (BOB, [0.0, 1.0, 0.1, 0.0], [0.5, 0.75**0.5, 0.0, 0.0])]
    for body in (
        {"representation_ids": [str(f) for f in faces], "new_person_name": "Bob"},
        {"representation_ids": [str(s.add(CARA))], "new_person_name": "Cara"},
    ):
        assert (await api.client.post(NAME, json=body)).status_code == 200
    s.add([0.8, 0.6, 0.0, 0.0])

    [group] = (await read(api))["groups"]

    assert group["suggested"]["person"]["display_name"] == "Bob"
    assert group["faces"][0]["similarity"] == pytest.approx(0.8 * 0.5 + 0.6 * 0.75**0.5)


async def test_a_clear_disagreement_inside_a_group_suggests_nobody(
    api: Api, new_id: SeededUUIDs
) -> None:
    s = scene(api, new_id)  # (the two faces are 0.72 alike; each is far closer to its own person)
    s.add([1.0, 0.4, 0.0, 0.0]), s.add([1.0, -0.4, 0.0, 0.0])
    placed = [s.add([1.0, 1.2, 0.0, 0.0]), s.add([1.0, -1.2, 0.0, 0.0])]
    for name, face in zip(("Ada", "Ben"), placed, strict=True):
        body = {"representation_ids": [str(face)], "new_person_name": name}
        assert (await api.client.post(NAME, json=body)).status_code == 200

    [group] = (await read(api))["groups"]

    assert (len(group["faces"]), group["suggested"]) == (2, None)
    assert [f["similarity"] for f in group["faces"]] == [None, None]
    assert [f["clear"] for f in group["faces"]] == [False, False]


async def test_a_suggestion_needs_the_score_and_the_lead_automatic_matching_needs(
    api: Api, new_id: SeededUUIDs
) -> None:
    s = scene(api, new_id)
    ada = s.person("Ada")
    for n in range(3):  # 0.40 is under the 0.45 a match needs
        s.add(vector(n), suggested=ada, score=0.40)
    body = await read(api)
    assert suggested_for(body) == [None]

    for n in range(3):  # 0.60 with Ben at 0.55: a lead of 0.05 is under the 0.10 a match needs
        s.add(vector(10 + n), suggested=ada, score=0.60, also=((s.person(), 0.55),))
    assert suggested_for(await read(api)) == [None]


async def test_the_same_faces_give_the_same_groups_in_the_same_order(
    api: Api, new_id: SeededUUIDs
) -> None:
    s = scene(api, new_id)
    for vector in (ALICE, BOB, CARA, ALICE, BOB, ALICE):
        s.add(vector)

    first = await read(api)

    assert await read(api) == first
    assert [len(g) for g in shown(first)] == [3, 2, 1]  # the biggest first


async def test_the_groups_are_read_a_page_at_a_time(api: Api, new_id: SeededUUIDs) -> None:
    s = scene(api, new_id)
    for vector in (ALICE, ALICE, ALICE, BOB, BOB, CARA):
        s.add(vector)

    everything = shown(await read(api))
    first = await read(api, limit=2)
    second = await read(api, limit=2, offset=2)

    assert shown(first) + shown(second) == everything
    assert (first["total_groups"], first["total_faces"]) == (3, 6)
    assert shown(await read(api, offset=3)) == []


# --- B3: reading saves nothing ---------------------------------------------------------------


async def test_reading_the_screen_changes_nothing_in_the_library(
    api: Api, new_id: SeededUUIDs
) -> None:
    s = scene(api, new_id)
    alice = s.person()
    for vector in (ALICE, ALICE, BOB):
        s.add(vector, suggested=alice)
    before = dump(api)

    await read(api)
    await read(api, limit=1, offset=1)

    assert dump(api) == before


# --- B5: naming ------------------------------------------------------------------------------


def named(api: Api) -> dict[str, list[Any]]:
    assert api.backend.library is not None
    with api.backend.library.session_factory() as session:
        return {
            "occurrences": list(session.scalars(select(Occurrence.identity_id))),
            "identities": list(session.scalars(select(Identity.id))),
            "people": list(session.scalars(select(Person.display_name))),
            "corrections": [
                e.payload_json["action"]
                for e in session.scalars(select(Evidence).where(Evidence.kind == "USER_CORRECTION"))
            ],
        }


async def test_faces_can_be_given_to_the_person_suggested(api: Api, new_id: SeededUUIDs) -> None:
    s = scene(api, new_id)
    alice = s.person()
    faces = [s.add(ALICE, suggested=alice), s.add(ALICE, suggested=alice)]

    response = await api.client.post(
        NAME, json={"representation_ids": list(map(str, faces)), "identity_id": str(alice)}
    )

    assert response.status_code == 200, response.text
    assert response.json()["identity_id"] == str(alice)
    assert len(response.json()["occurrence_ids"]) == 2
    assert named(api)["occurrences"] == [alice, alice]
    assert (await read(api))["groups"] == []


async def test_faces_can_be_given_to_anyone_in_the_library(api: Api, new_id: SeededUUIDs) -> None:
    s = scene(api, new_id)
    bob = s.person("Bob")
    face = s.add(ALICE, suggested=s.person("Alice"))

    response = await api.client.post(
        NAME, json={"representation_ids": [str(face)], "identity_id": str(bob)}
    )

    assert response.status_code == 200, response.text
    assert named(api)["occurrences"] == [bob]


async def test_faces_can_be_given_to_one_new_person_with_a_name(
    api: Api, new_id: SeededUUIDs
) -> None:
    s = scene(api, new_id)
    faces = [s.add(ALICE), s.add(ALICE), s.add(ALICE)]
    before = named(api)

    response = await api.client.post(
        NAME, json={"representation_ids": list(map(str, faces)), "new_person_name": "  Cara  "}
    )

    assert response.status_code == 200, response.text
    after = named(api)
    assert len(after["identities"]) == len(before["identities"]) + 1  # one, not three
    assert after["people"] == ["Cara"]
    assert len(set(after["occurrences"])) == 1
    assert str(after["occurrences"][0]) == response.json()["identity_id"]
    assert sorted(after["corrections"]) == ["RESOLVE", "RESOLVE", "RESOLVE_NEW"]
    assert (await read(api))["groups"] == []


async def test_a_new_person_with_a_name_in_use_is_asked_about_first(
    api: Api, new_id: SeededUUIDs
) -> None:
    s = scene(api, new_id)
    alice = s.person("Alice")
    faces = [str(s.add(ALICE)), str(s.add(ALICE))]
    before = dump(api)

    asked = await api.client.post(
        NAME, json={"representation_ids": faces, "new_person_name": " ALICE "}
    )

    [found] = error(asked, 409, "PERSON_NAME_IN_USE")["details"]["people"]
    assert found["identity_id"] == str(alice)
    assert dump(api) == before  # nothing was saved: not a face, an identity or a person

    same = await api.client.post(
        NAME, json={"representation_ids": faces, "identity_id": str(alice)}
    )
    assert same.status_code == 200, same.text
    after = named(api)
    assert after["people"] == ["Alice"]  # one Alice, with both faces
    assert after["occurrences"] == [alice, alice]


async def test_two_different_people_can_still_share_a_name(api: Api, new_id: SeededUUIDs) -> None:
    s = scene(api, new_id)
    s.person("Alice")
    face = s.add(BOB)

    response = await api.client.post(
        NAME,
        json={
            "representation_ids": [str(face)],
            "new_person_name": "Alice",
            "allow_same_name": True,
        },
    )

    assert response.status_code == 200, response.text
    assert named(api)["people"] == ["Alice", "Alice"]


async def test_someone_known_by_name_only_gets_faces_again(api: Api, new_id: SeededUUIDs) -> None:
    s = scene(api, new_id)
    s.person("Alice")
    [alice] = (await api.client.get("/api/v1/people")).json()["items"]
    forgotten = await api.client.post(f"/api/v1/people/{alice['id']}/forget")
    assert forgotten.status_code in (202, 204)
    face = str(s.add(ALICE))

    asked = await api.client.post(
        NAME, json={"representation_ids": [face], "new_person_name": "Alice"}
    )
    assert error(asked, 409, "PERSON_NAME_IN_USE")["details"]["people"] == [
        {"person_id": alice["id"], "identity_id": None}
    ]
    same = await api.client.post(
        NAME, json={"representation_ids": [face], "person_id": alice["id"]}
    )

    assert same.status_code == 200, same.text
    [only] = (await api.client.get("/api/v1/people")).json()["items"]
    assert (only["id"], only["identity_count"]) == (alice["id"], 1)
    nobody = {"representation_ids": [face], "person_id": str(uuid.uuid4())}
    error(await api.client.post(NAME, json=nobody), 404, "PERSON_NOT_FOUND")


async def test_if_one_face_changed_meanwhile_nothing_is_saved(
    api: Api, new_id: SeededUUIDs
) -> None:
    s = scene(api, new_id)
    faces = [s.add(ALICE), s.add(ALICE), s.add(ALICE)]
    taken = await api.client.post(
        f"/api/v1/representations/{faces[1]}/resolve", json={"identity_id": None}
    )
    assert taken.status_code == 200  # someone named this one on the picture's own page
    library_person = str(s.person())
    before = dump(api)

    for target in ({"new_person_name": "Cara"}, {"identity_id": library_person}):
        response = await api.client.post(
            NAME, json={"representation_ids": list(map(str, faces)), **target}
        )

        body = error(response, 409, "FACES_CHANGED")
        assert body["details"]["representation_ids"] == [str(faces[1])]
        assert "Nothing was saved" in body["message"]
        assert dump(api) == before  # not a face, an identity or a person


async def test_a_face_that_does_not_exist_cancels_the_whole_naming(
    api: Api, new_id: SeededUUIDs
) -> None:
    s = scene(api, new_id)
    faces = [s.add(ALICE), s.add(ALICE)]
    before = dump(api)

    response = await api.client.post(
        NAME,
        json={
            "representation_ids": [str(faces[0]), str(uuid.uuid4())],
            "new_person_name": "Cara",
        },
    )

    error(response, 409, "FACES_CHANGED")
    assert dump(api) == before


async def test_a_face_of_a_deleted_picture_cannot_be_named(api: Api, new_id: SeededUUIDs) -> None:
    s = scene(api, new_id)
    face = s.add(ALICE, source_fields={"state": "DELETED"})
    before = dump(api)

    response = await api.client.post(
        NAME, json={"representation_ids": [str(face)], "new_person_name": "Cara"}
    )

    error(response, 409, "FACES_CHANGED")
    assert dump(api) == before


async def test_a_picture_recycled_after_it_was_shown_cannot_be_named(
    api: Api, new_id: SeededUUIDs
) -> None:
    s = scene(api, new_id)
    shown = s.add(ALICE)
    camera = s.add(  # never listed, so never nameable here
        ALICE, source_fields={"kind": "CAMERA", "original_artifact_id": None}, at_ms=0
    )
    recycled = s.add(ALICE)
    assert api.backend.library is not None
    with api.backend.library.session_factory() as session:
        session.execute(
            update(Source)
            .where(
                Source.id
                == session.scalar(
                    select(Observation.source_id)
                    .join(Representation, Representation.observation_id == Observation.id)
                    .where(Representation.id == recycled)
                )
            )
            .values(state="RECYCLED")
        )
        session.commit()
    before = dump(api)

    response = await api.client.post(
        NAME,
        json={
            "representation_ids": [str(shown), str(camera), str(recycled)],
            "new_person_name": "Cara",
        },
    )

    body = error(response, 409, "FACES_CHANGED")
    assert sorted(body["details"]["representation_ids"]) == sorted([str(camera), str(recycled)])
    assert dump(api) == before


async def test_a_request_that_does_not_say_what_to_do_is_refused(
    api: Api, new_id: SeededUUIDs
) -> None:
    s = scene(api, new_id)
    face = str(s.add(ALICE))
    who = str(s.person())
    before = dump(api)
    for body in (
        {"representation_ids": [], "new_person_name": "Cara"},
        {"representation_ids": [face]},
        {"representation_ids": [face], "identity_id": who, "new_person_name": "Cara"},
        {"representation_ids": [face], "new_person_name": "   "},
        {"representation_ids": [face, face], "new_person_name": "Cara"},
    ):
        assert (await api.client.post(NAME, json=body)).status_code == 422, body
    assert dump(api) == before


async def test_a_person_who_is_not_in_the_library_is_refused(api: Api, new_id: SeededUUIDs) -> None:
    s = scene(api, new_id)
    face = str(s.add(ALICE))
    assert api.backend.library is not None
    with api.backend.library.session_factory() as session:
        pending = ModelFactory(session, api.clock, new_id).identity(state="PENDING").id
        session.commit()
    before = dump(api)

    for who in (uuid.uuid4(), pending):
        response = await api.client.post(
            NAME, json={"representation_ids": [face], "identity_id": str(who)}
        )
        error(response, 404, "IDENTITY_NOT_FOUND")
    assert dump(api) == before


async def test_naming_is_announced(api: Api, new_id: SeededUUIDs) -> None:
    s = scene(api, new_id)
    faces = [s.add(ALICE), s.add(ALICE)]
    subscription = api.backend.events.subscribe()
    try:
        await api.client.post(
            NAME, json={"representation_ids": list(map(str, faces)), "new_person_name": "Cara"}
        )
        announced = subscription.queue.qsize()
    finally:
        api.backend.events.unsubscribe(subscription)

    assert announced >= 1


# --- B6: the same history as naming one face --------------------------------------------------


def history(api: Api, representation_ids: list[uuid.UUID]) -> list[dict[str, Any]]:
    """What each face now cites: its correction and the abstention it resolved."""
    assert api.backend.library is not None
    with api.backend.library.session_factory() as session:
        rows = []
        for face in representation_ids:
            [evidence] = session.scalars(
                select(Evidence)
                .join(EvidenceRepresentation, EvidenceRepresentation.evidence_id == Evidence.id)
                .where(
                    Evidence.kind == "USER_CORRECTION",
                    EvidenceRepresentation.representation_id == face,
                )
            )
            abstention = session.get(
                Evidence, uuid.UUID(evidence.payload_json["resolves_evidence_id"])
            )
            assert abstention is not None
            rows.append(
                {
                    "keys": sorted(evidence.payload_json),
                    "action": evidence.payload_json["action"],
                    "resolves": abstention.kind,
                    "source": evidence.source_id == abstention.source_id,
                    "subject": evidence.subject_identity_id is not None,
                    "occurrence": session.scalar(
                        select(Occurrence.id).where(
                            Occurrence.id == uuid.UUID(evidence.payload_json["occurrence_id"])
                        )
                    )
                    is not None,
                }
            )
        return rows


async def test_each_face_keeps_the_history_that_naming_it_alone_leaves(
    api: Api, new_id: SeededUUIDs
) -> None:
    s = scene(api, new_id)
    alice = s.person()
    together = [s.add(ALICE, suggested=alice), s.add(ALICE, suggested=alice)]
    alone = s.add(ALICE, suggested=alice)

    batch = await api.client.post(
        NAME, json={"representation_ids": list(map(str, together)), "identity_id": str(alice)}
    )
    single = await api.client.post(
        f"/api/v1/representations/{alone}/resolve", json={"identity_id": str(alice)}
    )

    assert batch.status_code == 200
    assert single.status_code == 200
    one = history(api, [alone])[0]
    assert history(api, together) == [one, one]


async def test_a_named_face_can_be_corrected_afterwards(api: Api, new_id: SeededUUIDs) -> None:
    s = scene(api, new_id)
    bob = s.person("Bob")
    faces = [s.add(ALICE), s.add(ALICE)]
    made = await api.client.post(
        NAME, json={"representation_ids": list(map(str, faces)), "new_person_name": "Cara"}
    )
    identity = made.json()["identity_id"]
    [first, _] = made.json()["occurrence_ids"]

    moved = await api.client.post(
        f"/api/v1/occurrences/{first}/reassign",
        json={"expected_identity_id": identity, "identity_id": str(bob)},
    )

    assert moved.status_code == 200, moved.text
    assert moved.json()["identity_id"] == str(bob)
    assert named(api)["corrections"].count("REASSIGN") == 1


# --- B8: 2,000 unplaced faces ------------------------------------------------------------------


async def test_two_thousand_unplaced_faces_are_still_read_in_a_few_seconds(
    api: Api, new_id: SeededUUIDs
) -> None:
    assert api.backend.library is not None
    rng = np.random.default_rng(5)
    people = rng.normal(size=(150, 512)).astype(np.float32)
    with api.backend.library.session_factory() as session:
        build = ModelFactory(session, api.clock, new_id)
        space = build.representation_space(dimension=512).id
        for n in range(2000):
            vector = people[n % 150] + rng.normal(scale=0.02, size=512).astype(np.float32)
            run = build.run()
            seen = build.observation(run, state="ACTIVE")
            build.representation(
                seen,
                state="ACTIVE",
                ann_key=n + 1,
                identity_id=None,
                representation_space_id=space,
                vector=vector.tobytes(),
                vector_dimension=512,
            )
        session.commit()

    started = time.perf_counter()
    body = await read(api)
    seconds = time.perf_counter() - started

    print(f"B8: {body['total_faces']} faces -> {body['total_groups']} groups in {seconds:.2f} s")
    assert (body["total_faces"], body["grouped_faces"]) == (2000, 2000)
    assert len(body["groups"]) == 20  # a page, not everything
    assert seconds < 10


# --- unclear and ignored faces -----------------------------------------------------------------


async def test_a_group_of_only_unclear_faces_is_listed_apart(api: Api, new_id: SeededUUIDs) -> None:
    s = scene(api, new_id)
    clear, doubtful = s.add(ALICE), s.add(ALICE, score_seen=0.55)  # one clear face is enough
    known = s.add(CARA, score_seen=0.55, suggested=s.person())  # and so is a person it resembles
    blurred = s.add(BOB, score_seen=0.55)

    first, unclear = await read(api), await read(api, show="unclear")

    assert sorted(shown(first)) == sorted([sorted([str(clear), str(doubtful)]), [str(known)]])
    assert shown(unclear) == [[str(blurred)]]
    assert (first["total_faces"], first["unclear_faces"], first["total_groups"]) == (4, 1, 2)
    assert (unclear["total_faces"], unclear["unclear_faces"], unclear["total_groups"]) == (4, 1, 1)


async def test_a_small_face_is_unclear_when_the_picture_size_is_known(
    api: Api, new_id: SeededUUIDs
) -> None:
    s = scene(api, new_id)  # (a face is a fifth of the width and three tenths of the height)
    small = s.add(ALICE, source_fields={"width": 200, "height": 200})
    large = s.add(BOB, source_fields={"width": 2000, "height": 2000})

    assert shown(await read(api)) == [[str(large)]]
    assert shown(await read(api, show="unclear")) == [[str(small)]]


async def test_a_face_turned_far_away_is_unclear(api: Api, new_id: SeededUUIDs) -> None:
    s = scene(api, new_id)
    big = {"width": 2000, "height": 2000}
    eyes, mouth = [[0.4, 0.4], [0.5, 0.4]], [[0.42, 0.5], [0.48, 0.5]]
    ahead = s.add(ALICE, source_fields=big, points=[*eyes, [0.45, 0.45], *mouth])
    away = s.add(BOB, source_fields=big, points=[*eyes, [0.52, 0.45], *mouth])

    assert shown(await read(api)) == [[str(ahead)]]
    assert shown(await read(api, show="unclear")) == [[str(away)]]


async def test_a_damaged_face_of_someone_known_is_passed_over(
    api: Api, new_id: SeededUUIDs, monkeypatch: pytest.MonkeyPatch
) -> None:
    s = scene(api, new_id)
    ada, ben, cara = s.person("Ada"), s.person("Ben"), s.person("Cara")
    face = s.add(ALICE, suggested=ada, score=0.6, also=((ben, 0.55), (cara, 0.1)))
    assert suggested_for(await read(api)) == [None]  # Ada and Ben are too close to call
    assert api.backend.library is not None
    damaged = (float32_vector([0.0] * 4), float32_vector([float("nan")] * 4))
    with api.backend.library.session_factory() as session:
        build = ModelFactory(session, api.clock, new_id)
        for n, vector in enumerate(damaged):  # two more faces of Ben, and all there is of Cara
            for who in (ben, cara):
                seen = build.observation(build.run(), state="ACTIVE")
                build.representation(
                    seen,
                    state="ACTIVE",
                    ann_key=900 + 10 * n + (who == ben),
                    identity_id=who,
                    representation_space_id=s.space,
                    vector=vector,
                )
        session.execute(
            update(Representation)
            .where(Representation.identity_id == cara)
            .values(vector=damaged[0])
        )
        session.commit()
    monkeypatch.setattr(known_people, "AT_A_TIME", 1)

    body = await read(api)

    assert shown(body) == [[str(face)]]
    assert suggested_for(body) == [None]  # Ben is still there, as close as he was


async def test_nobody_is_offered_for_an_ignored_face(api: Api, new_id: SeededUUIDs) -> None:
    s = scene(api, new_id)
    face = s.add(ALICE, suggested=s.person("Ada"), score=0.7)
    body = {"representation_ids": [str(face)], "ignored": True}
    assert (await api.client.post(IGNORE, json=body)).status_code == 204

    [group] = (await read(api, show="ignored"))["groups"]

    assert group["suggested"] is None


async def test_ignored_faces_leave_the_screen_and_can_be_put_back(
    api: Api, new_id: SeededUUIDs
) -> None:
    s = scene(api, new_id)
    alice, bob = s.add(ALICE), s.add(BOB)

    done = await api.client.post(IGNORE, json={"representation_ids": [str(bob)]})

    assert done.status_code == 204, done.text
    left, aside = await read(api), await read(api, show="ignored")
    assert shown(left) == [[str(alice)]]
    assert (left["total_faces"], left["ignored_faces"]) == (1, 1)
    assert shown(aside) == [[str(bob)]]
    assert (aside["total_faces"], aside["unclear_faces"], aside["ignored_faces"]) == (1, 0, 1)

    back = await api.client.post(IGNORE, json={"representation_ids": [str(bob)], "ignored": False})

    assert back.status_code == 204, back.text
    assert len((await read(api))["groups"]) == 2
    assert (await read(api, show="ignored"))["groups"] == []


async def test_ignoring_a_face_that_changed_meanwhile_saves_nothing(
    api: Api, new_id: SeededUUIDs
) -> None:
    s = scene(api, new_id)
    alice, bob = s.add(ALICE), s.add(BOB)
    named = await api.client.post(
        NAME, json={"representation_ids": [str(bob)], "new_person_name": "Bob"}
    )
    assert named.status_code == 200, named.text

    refused = await api.client.post(IGNORE, json={"representation_ids": [str(alice), str(bob)]})

    assert error(refused, 409, "FACES_CHANGED")["details"] == {"representation_ids": [str(bob)]}
    assert (await read(api))["ignored_faces"] == 0


async def test_an_ignored_face_can_still_be_named(api: Api, new_id: SeededUUIDs) -> None:
    s = scene(api, new_id)
    alice = str(s.add(ALICE))
    await api.client.post(IGNORE, json={"representation_ids": [alice]})

    named = await api.client.post(
        NAME, json={"representation_ids": [alice], "new_person_name": "Alice"}
    )

    assert named.status_code == 200, named.text
    assert (await read(api, show="ignored"))["ignored_faces"] == 0

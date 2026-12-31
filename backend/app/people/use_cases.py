"""Person and Identity-Person association mutations (PERSISTENCE_IMPLEMENTATION.md §8-§9).

Reassigning which Person an Identity is linked to is how a previously wrong link is corrected
(TST-013 / TESTING_STRATEGY.md ID-03): ending the current active association and creating a new
one preserves why the earlier decision was made, rather than overwriting it. Renaming a Person
changes only its display name; it never touches any linked Identity's own identifier or history
(TST-014).

Functions flush but do not commit: the caller owns the transaction boundary
(PERSISTENCE_IMPLEMENTATION.md §26).
"""

import uuid
from collections.abc import Callable
from datetime import datetime

from sqlalchemy import func, select, true
from sqlalchemy.orm import Session

from backend.app.identities.models import Evidence, EvidenceKind, Identity, IdentityState
from backend.app.identities.use_cases import (
    IdentityManagerError,
    StaleRevisionError,
    touch_identity,
)
from backend.app.people.models import (
    AssociationState,
    IdentityPersonAssociation,
    Person,
    PersonState,
)
from backend.infrastructure.db.optimistic import optimistic_locked_update

SAME_NAME_SHOWN = 20  # people with one name to choose from


class NameInUseError(IdentityManagerError):
    """Someone already has this name. It may be the same person or another one with that name, so
    the caller asks (identity model 2.3: a shared name never merges people)."""

    def __init__(self, people: list[tuple[uuid.UUID, uuid.UUID | None]]) -> None:
        super().__init__("another person already has this name")
        # Each person, with one of their identities (None: known by name only).
        self.people = people


def _refuse_name_in_use(
    session: Session, normalized_name: str, *, except_person_id: uuid.UUID | None = None
) -> None:
    people = session.execute(
        select(Person.id, func.min(Identity.id))
        .outerjoin(
            IdentityPersonAssociation,
            (IdentityPersonAssociation.person_id == Person.id)
            & (IdentityPersonAssociation.state == AssociationState.ACTIVE),
        )
        .outerjoin(
            Identity,
            (Identity.id == IdentityPersonAssociation.identity_id)
            & (Identity.state == IdentityState.ACTIVE),
        )
        .where(
            Person.state == PersonState.ACTIVE,
            Person.normalized_name == normalized_name,
            Person.id != except_person_id if except_person_id is not None else true(),
        )
        .group_by(Person.id)
        .order_by(Person.created_at, Person.id)
        .limit(SAME_NAME_SHOWN)
    ).all()
    if people:
        raise NameInUseError([(person_id, identity_id) for person_id, identity_id in people])


def _active_association(
    session: Session, identity_id: uuid.UUID
) -> IdentityPersonAssociation | None:
    return session.scalar(
        select(IdentityPersonAssociation).where(
            IdentityPersonAssociation.identity_id == identity_id,
            IdentityPersonAssociation.state == AssociationState.ACTIVE,
        )
    )


def assign_identity_to_person(
    session: Session,
    identity_id: uuid.UUID,
    person_id: uuid.UUID,
    *,
    new_id: Callable[[], uuid.UUID],
    clock: Callable[[], datetime],
    payload_schema_version: int = 1,
) -> IdentityPersonAssociation:
    """Link an Identity to a Person, ending any current active link first (§9).

    Calling this again for an identity that already has an active link to a *different* person
    is how a wrong link gets corrected: the old association becomes `SUPERSEDED`, never deleted,
    and its own `Evidence` row is untouched — only a new `Evidence` row is added, explaining the
    change.

    Deliberately does not take an `expected_revision` for the identity, so it checks state
    (`session.get` + a plain read) rather than §9's literal "lock/reload" wording. This matches
    `assign_representation_to_identity`'s already-established precedent (PR #6); the unique
    active-association index still rejects a genuine race.
    """
    identity = session.get(Identity, identity_id)
    if identity is None:
        raise IdentityManagerError(f"identity {identity_id} does not exist")
    if identity.state != IdentityState.ACTIVE:
        # Symmetric with assign_representation_to_identity's rule (identities/use_cases.py):
        # only an active identity receives a new authoritative link.
        raise IdentityManagerError(
            f"identity {identity_id} is {identity.state}, not ACTIVE; only an active identity"
            " can be linked to a person"
        )
    person = session.get(Person, person_id)
    if person is None:
        raise IdentityManagerError(f"person {person_id} does not exist")
    if person.state != PersonState.ACTIVE:
        raise IdentityManagerError(f"person {person_id} is {person.state}, not ACTIVE")

    current = _active_association(session, identity_id)
    if current is not None and current.person_id == person_id:
        raise IdentityManagerError(
            f"identity {identity_id} is already linked to person {person_id}"
        )

    now = clock()
    previous_person_id = current.person_id if current is not None else None
    if current is not None:
        # A plain increment, not optimistic_locked_update: `current` was fetched by this same
        # transaction moments ago, so there is nothing to race against under SQLite's
        # single-writer model. A future multi-writer backend would need this guarded too.
        current.state = AssociationState.SUPERSEDED
        current.ended_at = now
        current.revision += 1

    evidence = Evidence(
        id=new_id(),
        kind=EvidenceKind.IDENTITY_ASSIGNED_TO_PERSON,
        subject_identity_id=identity_id,
        subject_person_id=person_id,
        payload_schema_version=payload_schema_version,
        payload_json={
            "previous_person_id": str(previous_person_id) if previous_person_id else None
        },
        created_at=now,
    )
    session.add(evidence)
    session.flush()  # evidence.id is set by default, but the row must exist for the FK below

    association = IdentityPersonAssociation(
        id=new_id(),
        identity_id=identity_id,
        person_id=person_id,
        state=AssociationState.ACTIVE,
        evidence_id=evidence.id,
        created_at=now,
    )
    session.add(association)
    session.flush()
    touch_identity(session, identity, now)  # (its Person changed: an earlier view is stale)
    return association


def remove_identity_from_person(
    session: Session,
    identity_id: uuid.UUID,
    *,
    new_id: Callable[[], uuid.UUID],
    clock: Callable[[], datetime],
    payload_schema_version: int = 1,
) -> IdentityPersonAssociation:
    """End an Identity's current Person link without creating a new one.

    Unlike assignment, this does not require the identity to be `ACTIVE`: it only ends an
    existing row, so it cannot create an invalid new link regardless of the identity's state.
    """
    current = _active_association(session, identity_id)
    if current is None:
        raise IdentityManagerError(f"identity {identity_id} has no active person association")

    now = clock()
    evidence = Evidence(
        id=new_id(),
        kind=EvidenceKind.IDENTITY_REMOVED_FROM_PERSON,
        subject_identity_id=identity_id,
        subject_person_id=current.person_id,
        payload_schema_version=payload_schema_version,
        payload_json={"association_id": str(current.id)},
        created_at=now,
    )
    session.add(evidence)
    session.flush()

    # A plain increment; see the matching comment in assign_identity_to_person for why an
    # optimistic-locked UPDATE isn't needed here under SQLite's single-writer model.
    current.state = AssociationState.REMOVED
    current.ended_at = now
    current.revision += 1
    session.flush()
    identity = session.get(Identity, identity_id)
    assert identity is not None  # (a Person link cannot outlive its identity: foreign key)
    touch_identity(session, identity, now)  # (its Person changed: an earlier view is stale)
    return current


def name_identity(
    session: Session,
    identity_id: uuid.UUID,
    display_name: str,
    *,
    allow_same_name: bool = False,
    new_id: Callable[[], uuid.UUID],
    clock: Callable[[], datetime],
) -> tuple[Person, IdentityPersonAssociation]:
    """Name an unnamed Identity: create the Person and link it, in the caller's one transaction.

    This is the normal way a Person comes to exist (owner decision 2026-10-07): an unknown
    Identity never has a placeholder Person, and a Person is never created without the Identity
    that prompted it. An Identity that already has a Person is refused (rename that Person, or
    correct the link with `assign_identity_to_person`). A name someone already has is refused with
    `NameInUseError` unless `allow_same_name` says this is a different person.
    """
    name = display_name.strip()
    if not name:
        raise IdentityManagerError("a person's name cannot be empty")
    identity = session.get(Identity, identity_id)
    if identity is None:
        raise IdentityManagerError(f"identity {identity_id} does not exist")
    if identity.state != IdentityState.ACTIVE:  # (checked first: no person is made for nothing)
        raise IdentityManagerError(
            f"identity {identity_id} is {identity.state}, not ACTIVE; only an active identity"
            " can be named"
        )
    if _active_association(session, identity_id) is not None:
        raise IdentityManagerError(
            f"identity {identity_id} already has a person; rename that person instead"
        )
    if not allow_same_name:
        _refuse_name_in_use(session, name.casefold())
    now = clock()
    person = Person(
        id=new_id(),
        state=PersonState.ACTIVE,
        display_name=name,
        normalized_name=name.casefold(),
        created_at=now,
        updated_at=now,
    )
    session.add(person)
    session.flush()
    association = assign_identity_to_person(
        session, identity_id, person.id, new_id=new_id, clock=clock
    )
    return person, association


def rename_person(
    session: Session,
    person_id: uuid.UUID,
    display_name: str,
    *,
    expected_revision: int,
    allow_same_name: bool = False,
    new_id: Callable[[], uuid.UUID],
    clock: Callable[[], datetime],
) -> Person:
    """Change a Person's display name (§38: a semantic event, never visual evidence).

    Never touches any linked Identity's own identifier or state (TST-014): renaming only updates
    this one `people` row and appends one `PERSON_RENAMED` Evidence row (owner decision
    2026-10-07). The Evidence records the revisions, not the names: it is immutable, and a name is
    personal data that must stay changeable. A name someone else has is refused as in
    `name_identity`, but not when only the case or spacing of this person's own name changes.
    """
    name = display_name.strip()
    if not name:
        raise IdentityManagerError("a person's name cannot be empty")
    display_name = name
    normalized_name = display_name.casefold()
    # The write comes first: it takes the lock, so simultaneous renames queue and all but one are
    # stale. A refused name undoes it with the caller's transaction.
    rowcount = optimistic_locked_update(
        session,
        Person,
        person_id,
        expected_revision=expected_revision,
        values={
            "display_name": display_name,
            "updated_at": clock(),
        },
    )
    if rowcount == 0:
        _raise_rename_conflict(session, person_id, expected_revision)
    session.flush()
    # populate_existing: optimistic_locked_update disables session-sync (see its docstring), so
    # this session's cached copy cannot be trusted otherwise.
    person = session.get(Person, person_id, populate_existing=True)
    assert person is not None  # the UPDATE above just matched this row
    if person.normalized_name != normalized_name:
        if not allow_same_name:
            _refuse_name_in_use(session, normalized_name, except_person_id=person_id)
        person.normalized_name = normalized_name
    session.add(
        Evidence(
            id=new_id(),
            kind=EvidenceKind.PERSON_RENAMED,
            subject_person_id=person_id,
            payload_schema_version=1,
            payload_json={"previous_revision": expected_revision, "revision": person.revision},
            created_at=person.updated_at,
        )
    )
    session.flush()
    return person


def _raise_rename_conflict(session: Session, person_id: uuid.UUID, expected_revision: int) -> None:
    person = session.get(Person, person_id, populate_existing=True)
    if person is None:
        raise IdentityManagerError(f"person {person_id} does not exist")
    raise StaleRevisionError(
        f"person {person_id} is at revision {person.revision}, expected {expected_revision}"
    )

"""The IndexCoordinator: replays durable `IndexOperation`s into the per-space USearch indexes.

PERSISTENCE_IMPLEMENTATION.md §17 and §23. SQLite is authoritative; the index is derived. A use case
that makes a representation ANN-eligible (or not) writes an `IndexOperation` in the same transaction
(INDEX-01: "no code is allowed to mutate USearch first and hope that SQLite catches up"). The
coordinator is the normal sole writer to USearch. For each pending operation it re-reads the
representation, because the operation only says what was wanted and the row says what is true, then
applies it as a *desired state*, so replaying one is harmless:

* `ADD`: ensure the representation's vector is present under its `ann_key`, if it is still `ACTIVE`
  and eligible (its identity is `ACTIVE`, or it has no identity as an accepted abstention,
  persistence §6.2). A representation that is no longer
  eligible is left alone; the `REMOVE` that its loss of eligibility queued deals with it.
* `REMOVE`: ensure its key is absent, whatever the index currently holds. Removing a key from a
  USearch index and saving it does *not* remove the vector's bytes from the saved file (probed: they
  are still in it), so the `REMOVE` of a representation being *erased* (`ERASING`), or one that has
  no key left, is applied by rebuilding the space's index from SQLite, which excludes it, and
  confirming no older generation file, which would still hold the vector, remains (CONTEXT open
  question 25). All the `REMOVE`s of one space in a pass share that one rebuild. An ordinary
  `REMOVE` (a representation that merely stops being eligible) is applied in place.
* No `REMOVE` is marked `APPLIED` while a superseded generation file of its space remains on disk
  (persistence §23): it is retried with backoff instead.

The index generation is persisted *before* any operation is marked `APPLIED`. A crash between the
two leaves the operations `PENDING`; replaying them finds the index already right and only marks
them applied. A failed operation is retried with a caller-supplied backoff until a caller-supplied
limit, then marked `FAILED`; neither number has a default, since choosing them would be an
unmeasured threshold.

Precondition: one process is the coordinator (§23) and it is the only writer of the index
directory, which lives in machine-local state under the desktop shell's single instance. Threads of
that process are serialized by a lock; a second coordinator in another process is not guarded
against (that is the library-lock question, CONTEXT 23). It does not decide identity truth; it
reads and writes only `index_operations`, and reads `representations`, `identities` and
`representation_spaces`.
"""

import threading
import uuid
from collections.abc import Callable, Iterator
from contextlib import AbstractContextManager
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import StrEnum
from functools import partial
from pathlib import Path

import numpy as np
from numpy.typing import NDArray
from sqlalchemy import or_, select
from sqlalchemy.orm import Session, sessionmaker

from backend.app.identities.models import Identity, IdentityState
from backend.app.memory.index_operation_repository import (
    DueOperation,
    IndexOperationRepository,
)
from backend.app.memory.models import (
    IndexOperationKind,
    IndexOperationState,
    Representation,
    RepresentationSpace,
    RepresentationSpaceState,
    RepresentationState,
)
from backend.infrastructure.db.unit_of_work import UnitOfWork
from backend.infrastructure.indexing.representation_index import (
    MANIFEST_NAME,
    IndexUnusableError,
    RepresentationIndex,
    open_or_rebuild,
)

# RepresentationSpace.metric (persistence §6) to USearch's metric name.
USEARCH_METRICS = {"COSINE": "cos"}

APPLY_ERROR = "APPLY_ERROR"


@dataclass(frozen=True)
class RetryPolicy:
    """`backoff(attempts_made)` is how long to wait before the next try."""

    max_attempts: int
    backoff: Callable[[int], timedelta]


@dataclass
class CoordinatorReport:
    applied: list[uuid.UUID] = field(default_factory=list)
    # Failed this time; will be tried again after the backoff.
    retrying: list[tuple[uuid.UUID, str]] = field(default_factory=list)
    # Out of attempts: marked FAILED.
    failed: list[tuple[uuid.UUID, str]] = field(default_factory=list)
    # Spaces whose persisted index was unusable and was rebuilt from SQLite.
    rebuilt_spaces: list[uuid.UUID] = field(default_factory=list)
    # ACTIVE representations a rebuild had to leave out because their stored vector is not a
    # valid vector for the space (wrong length, NaN or infinity): corrupt data, reported rather
    # than allowed to block the space.
    unindexable: list[uuid.UUID] = field(default_factory=list)
    # Spaces whose index was rebuilt to guarantee an erased representation's vector is gone.
    purged_spaces: list[uuid.UUID] = field(default_factory=list)
    # Superseded index files that `validate_indexes` could not remove (locked). Each still holds
    # every vector its generation was built with, so a rebuild that left one is not finished.
    leftover_files: list[str] = field(default_factory=list)


class _Effect(StrEnum):
    NONE = "NONE"
    CHANGED = "CHANGED"
    PURGE = "PURGE"  # the representation is erased: only a rebuild can guarantee it is gone


def decode_vector(blob: bytes, ndim: int) -> NDArray[np.float32]:
    """Canonical storage is contiguous little-endian float32 (§23): exactly `ndim` finite values."""
    if len(blob) != 4 * ndim:
        raise ValueError(f"a vector of {len(blob)} bytes is not {ndim} float32 values")
    vector = np.frombuffer(blob, dtype="<f4").astype(np.float32)
    if not np.isfinite(vector).all():
        raise ValueError("a vector must be finite (no NaN or infinity)")
    return vector


class IndexCoordinator:
    def __init__(
        self,
        session_factory: sessionmaker[Session],
        unit_of_work: UnitOfWork,
        index_root: Path,
        *,
        clock: Callable[[], datetime],
        new_id: Callable[[], uuid.UUID],
        retry: RetryPolicy,
    ) -> None:
        self._sessions = session_factory
        self._uow = unit_of_work
        self._root = index_root
        self._clock = clock
        self._new_id = new_id
        self._retry = retry
        self._lock = threading.Lock()
        # Each space's live index, read or written last. It is searched by anyone and never changed:
        # a pass changes a copy. Reading it from disk for every photograph took 0.5 s in a library
        # of 50,000 faces.
        self._live: dict[uuid.UUID, RepresentationIndex] = {}

    def index_directory(self, space_id: uuid.UUID) -> Path:
        return self._root / space_id.hex

    def open_for_recognition(self, space_id: uuid.UUID) -> RepresentationIndex:
        """A read-only index handle for recognition, failing closed (API section 65: a known-invalid
        index must not silently serve recognition).

        A space that never persisted an index is a valid empty one, but only while SQLite holds no
        eligible vector for it: a missing index over existing memory would answer "nobody here" and
        create duplicate identities, so that raises `IndexUnusableError`, as does any index that is
        present but unusable (corrupt, another space or dimension, a missing file). Pending `ADD`s
        are not an error: an index that lags is reported by retrieval as not converged.
        """
        live = self._live.get(space_id)
        if live is not None and live.is_live():
            return live
        ndim, metric = self._space(space_id)
        directory = self.index_directory(space_id)
        if (directory / MANIFEST_NAME).exists():
            opened = RepresentationIndex.open(
                directory, representation_space_id=space_id, ndim=ndim, metric=metric
            )
            self._live[space_id] = opened
            if not opened.is_live():  # (a pass has just replaced it: it may hold an erased face)
                self._live.pop(space_id, None)
            return opened
        if any(True for _ in self._active_keys(space_id)):
            raise IndexUnusableError("the index is missing but the space holds memory")
        return RepresentationIndex.empty(
            directory, representation_space_id=space_id, ndim=ndim, metric=metric
        )

    def exclusive(self) -> AbstractContextManager[object]:
        """Hold the coordinator's lock: no pass loads, changes, quarantines or persists an index
        while the caller holds it. Erasure finalizes under it, so no pass can create a quarantined
        copy of an erased vector between the check that none remains and the commit. Not
        reentrant: `apply_pending` and `validate_indexes` must not be called inside it."""
        return self._lock

    # --- one pass -------------------------------------------------------------------------

    def apply_pending(self, *, limit: int) -> CoordinatorReport:
        """Apply up to `limit` due operations, oldest first, one space at a time. Passes are
        serialized: two threads calling this cannot both load, change and persist one index."""
        with self._lock:
            report = CoordinatorReport()
            by_space: dict[uuid.UUID, list[DueOperation]] = {}
            for claimed in self._claim(limit):
                by_space.setdefault(claimed.space_id, []).append(claimed)
            for space_id, operations in by_space.items():
                self._apply_space(space_id, operations, report)
            return report

    def drain(self, *, batch: int) -> None:
        """Apply what is due when this starts, `batch` at a time: the index has caught up with
        everything accepted so far before the caller goes on. The budget is fixed at the start, so
        operations another loop queues meanwhile wait for the next drain and this always ends; an
        operation that fails is backed off (no longer due) and does not stop the rest. One pass was
        not enough: a video accepts thousands of faces at once, and an index left behind makes every
        later recognition abstain (`RETRIEVAL_INCOMPLETE`; M6 D8, 2026-11-12)."""
        with self._sessions() as session:
            budget = IndexOperationRepository(session).due_count(now=self._clock())
        while budget > 0:
            report = self.apply_pending(limit=min(batch, budget))
            settled = len(report.applied) + len(report.retrying) + len(report.failed)
            if not settled:
                return
            budget -= settled

    def validate_indexes(self, report: CoordinatorReport | None = None) -> list[uuid.UUID]:
        """Check the index of every ACTIVE space and rebuild any that is missing, unusable or stale.

        *Stale* means a sound file whose entries differ from what SQLite says belongs in it: a key
        missing or an extra one (a database restored from another moment, an operation that was
        never recorded). Pending operations let the index lag SQLite legitimately, but a rebuild
        from SQLite is then simply correct sooner, so startup does not tell the two apart. The
        index is derived and rebuildable (INDEX-02), and an unrebuilt stale index would answer
        recognition with entries SQLite no longer stands behind. A stale index is replaced, not
        quarantined: it is not damaged, and its old file, which still holds every vector it was
        built with, must not outlive the rebuild.

        `apply_pending` only opens the index of a space that has pending operations, so an index
        that went missing or corrupt while nothing was pending would go unnoticed until recognition
        found it empty. Startup runs this after recovery (§28: "index validation/rebuild
        scheduling"). Returns the spaces whose index was built or rebuilt from SQLite; a sound
        index is left exactly as it is. Deprecated spaces are historical and are not indexed (§29).

        With a `report`, a representation a rebuild had to leave out (`unindexable`) and a
        superseded index file that could not be removed (`leftover_files`) are recorded in it: a
        rebuild that left the old generation on disk is not finished, however it is reported.
        """
        report = report if report is not None else CoordinatorReport()
        rebuilt: list[uuid.UUID] = []
        with self._lock:
            with self._sessions() as session:
                spaces = (
                    session.execute(
                        select(RepresentationSpace.id).where(
                            RepresentationSpace.state == RepresentationSpaceState.ACTIVE
                        )
                    )
                    .scalars()
                    .all()
                )
            for space_id in spaces:
                ndim, metric = self._space(space_id)
                opened = open_or_rebuild(
                    self.index_directory(space_id),
                    representation_space_id=space_id,
                    ndim=ndim,
                    metric=metric,
                    entries=partial(self._active_entries, space_id, ndim, report.unindexable),
                    clock=self._clock,
                    new_id=self._new_id,
                )
                index = opened.index
                if opened.rebuilt:
                    rebuilt.append(space_id)
                elif self._is_stale(index, space_id):
                    index = RepresentationIndex.build(
                        self.index_directory(space_id),
                        representation_space_id=space_id,
                        ndim=ndim,
                        metric=metric,
                        entries=self._active_entries(space_id, ndim, report.unindexable),
                        clock=self._clock,
                        new_id=self._new_id,
                    )
                    rebuilt.append(space_id)
                report.leftover_files += [str(path) for path in index.stale_files()]
                self._live[space_id] = index
        return rebuilt

    def _is_stale(self, index: RepresentationIndex, space_id: uuid.UUID) -> bool:
        """Whether the index holds exactly the keys SQLite says belong in it."""
        expected = 0
        for key in self._active_keys(space_id):
            if not index.contains(key):
                return True
            expected += 1
        return expected != len(index)

    def _active_keys(self, space_id: uuid.UUID) -> Iterator[int]:
        """The keys `_active_entries` would yield, without reading any vector. The schema fixes a
        vector's length, so only a non-finite one is left out there and not here: it is caught by a
        rebuild, which reports it, so such a space is rebuilt at every start until its
        representation is dealt with."""
        with self._sessions() as session:
            rows = session.execute(
                select(Representation.ann_key)
                .outerjoin(Identity, Identity.id == Representation.identity_id)
                .where(
                    Representation.representation_space_id == space_id,
                    Representation.state == RepresentationState.ACTIVE,
                    or_(
                        Representation.identity_id.is_(None), Identity.state == IdentityState.ACTIVE
                    ),
                )
                .execution_options(yield_per=1000)
            )
            yield from (key for key in rows.scalars() if key is not None)

    def requeue_failed_operations(self) -> list[uuid.UUID]:
        """Give every `FAILED` operation a fresh set of attempts, once.

        Persistence §28: "pending/failed IndexOperation: wake coordinator with bounded
        retry/backoff". `FAILED` means this process ran out of attempts, which may have had a
        transient cause (a locked file, a full disk) that a restart has cleared. Each is put back to
        `PENDING`, due now, with its attempt count reset so the caller's `RetryPolicy` applies
        afresh; its failure code and detail are kept until the next outcome replaces them. That is
        the bound: one new set of attempts per call, and startup makes one call. One that would
        duplicate a `PENDING` operation for the same representation and kind (the schema allows
        only one) stays `FAILED`, since the pending one already says the same thing. Returns the
        operations requeued.
        """
        now = self._clock()
        with self._lock:
            return self._uow.write(
                lambda session: self._requeue_failed_in_transaction(session, now)
            )

    @staticmethod
    def _requeue_failed_in_transaction(session: Session, now: datetime) -> list[uuid.UUID]:
        """Re-read and requeue in one retriable write transaction.

        The UnitOfWork can invoke this more than once after a SQLite busy/locked rollback.  The
        list therefore comes wholly from the successful attempt, never from a stale read before
        the retry boundary.
        """
        repository = IndexOperationRepository(session)
        return [
            operation_id
            for operation_id in repository.failed_ids()
            if repository.requeue(operation_id, now=now)
        ]

    def _claim(self, limit: int) -> list[DueOperation]:
        with self._sessions() as session:
            return IndexOperationRepository(session).due(now=self._clock(), limit=limit)

    def _apply_space(
        self, space_id: uuid.UUID, operations: list[DueOperation], report: CoordinatorReport
    ) -> None:
        outcomes: dict[uuid.UUID, str | None] = {}  # operation id -> error, or None if applied
        live = self._live.get(space_id)  # (searched by others until the pass has replaced it)
        try:
            ndim, metric = self._space(space_id)
            if live is not None and live.is_live():
                index = live.copy()
                index.remove_leftovers()  # (one that was locked before, as opening it does)
            else:
                opened = open_or_rebuild(
                    self.index_directory(space_id),
                    representation_space_id=space_id,
                    ndim=ndim,
                    metric=metric,
                    entries=lambda: self._active_entries(space_id, ndim, report.unindexable),
                    clock=self._clock,
                    new_id=self._new_id,
                )
                if opened.rebuilt:
                    report.rebuilt_spaces.append(space_id)
                index = opened.index
            effects: dict[uuid.UUID, _Effect] = {}
            for operation in operations:
                try:
                    effects[operation.id] = self._apply_one(index, operation, ndim)
                    outcomes[operation.id] = None
                except Exception as error:  # noqa: BLE001 - one bad operation must not stop the rest
                    outcomes[operation.id] = f"{type(error).__name__}: {error}"
            if _Effect.PURGE in effects.values():
                self._purge(space_id, ndim, metric, operations, outcomes, report)
            else:
                if _Effect.CHANGED in effects.values():
                    # Persisted before anything is marked APPLIED (§17).
                    index.persist(clock=self._clock, new_id=self._new_id)
                self._require_retired(index, operations, outcomes, report)
                self._live[space_id] = index
        except Exception as error:  # noqa: BLE001 - the whole space's batch is retried
            self._live.pop(space_id, None)
            message = f"{type(error).__name__}: {error}"
            outcomes = {operation.id: message for operation in operations}
        self._settle(outcomes, report)

    @staticmethod
    def _require_retired(
        index: RepresentationIndex,
        operations: list[DueOperation],
        outcomes: dict[uuid.UUID, str | None],
        report: CoordinatorReport,
    ) -> None:
        """A `REMOVE` is not applied while a superseded generation file of its space is still on
        disk: that file still holds every vector its generation was built with (persistence §23).
        The `REMOVE`s of this pass fail (and are retried with backoff); an `ADD` is unaffected."""
        stale = index.stale_files()
        if not stale:
            return
        report.leftover_files += [str(path) for path in stale]
        message = f"the superseded index file {stale[0].name} could not be removed"
        for operation in operations:
            if operation.kind == IndexOperationKind.REMOVE and outcomes[operation.id] is None:
                outcomes[operation.id] = message

    def _purge(
        self,
        space_id: uuid.UUID,
        ndim: int,
        metric: str,
        operations: list[DueOperation],
        outcomes: dict[uuid.UUID, str | None],
        report: CoordinatorReport,
    ) -> None:
        """Rebuild the space's index from SQLite so that nothing erased survives in it.

        Not quarantined (that would keep the old file, and the vector with it), and the old
        generation's file must actually be gone afterwards: if it is locked the pass fails and is
        retried, rather than reporting an erased vector absent while it is still on disk. The
        batch's operations are then applied again to the new index, because a `REMOVE` means
        absent even for a representation SQLite still calls active.
        """
        rebuilt = RepresentationIndex.build(
            self.index_directory(space_id),
            representation_space_id=space_id,
            ndim=ndim,
            metric=metric,
            entries=self._active_entries(space_id, ndim, report.unindexable),
            clock=self._clock,
            new_id=self._new_id,
        )
        changed = False
        for operation in operations:
            if outcomes[operation.id] is None:
                changed |= self._apply_one(rebuilt, operation, ndim) is _Effect.CHANGED
        if changed:
            rebuilt.persist(clock=self._clock, new_id=self._new_id)
        stale = rebuilt.stale_files()
        if stale:
            raise OSError(f"the superseded index file {stale[0].name} could not be removed")
        report.purged_spaces.append(space_id)
        self._live[space_id] = rebuilt

    def _space(self, space_id: uuid.UUID) -> tuple[int, str]:
        with self._sessions() as session:
            space = session.get(RepresentationSpace, space_id)
            assert space is not None  # RESTRICT foreign key: an operation's space cannot vanish
            # The schema allows only COSINE today; a metric added later without a USearch name here
            # fails its space's operations (they are retried and then FAILED), not the others.
            return space.dimension, USEARCH_METRICS[space.metric]

    def _active_entries(
        self, space_id: uuid.UUID, ndim: int, unindexable: list[uuid.UUID]
    ) -> Iterator[tuple[int, NDArray[np.float32]]]:
        """The space's eligible representations, streamed: what a rebuild is made of (§23). Eligible
        means ACTIVE with an ACTIVE identity, or with no identity at all (an accepted `ABSTAIN`
        representation is unresolved candidate evidence, Persistence 6.2). One whose stored vector
        is not `ndim` finite float32
        values is left out and recorded in `unindexable`."""
        with self._sessions() as session:
            rows = session.execute(
                select(Representation.id, Representation.ann_key, Representation.vector)
                .outerjoin(Identity, Identity.id == Representation.identity_id)
                .where(
                    Representation.representation_space_id == space_id,
                    Representation.state == RepresentationState.ACTIVE,
                    or_(
                        Representation.identity_id.is_(None), Identity.state == IdentityState.ACTIVE
                    ),
                )
                .order_by(Representation.ann_key)
                .execution_options(yield_per=1000)
            )
            for representation_id, ann_key, blob in rows:
                try:
                    vector = decode_vector(blob, ndim)
                except ValueError:
                    unindexable.append(representation_id)
                    continue
                yield ann_key, vector

    def _apply_one(self, index: RepresentationIndex, operation: DueOperation, ndim: int) -> _Effect:
        """Re-read the representation and make the index match."""
        with self._sessions() as session:
            row = session.execute(
                select(
                    Representation.state,
                    Representation.ann_key,
                    Representation.vector,
                    Representation.representation_space_id,
                    Representation.identity_id,
                    Identity.state,
                )
                .outerjoin(Identity, Identity.id == Representation.identity_id)
                .where(Representation.id == operation.representation_id)
            ).one()  # RESTRICT foreign key: an operation's representation cannot vanish
        state, ann_key, blob, space_id, identity_id, identity_state = row
        if space_id != operation.space_id:
            raise ValueError("the operation and its representation name different spaces")
        if operation.kind == IndexOperationKind.REMOVE:
            if ann_key is None or state == RepresentationState.ERASING:
                # No key left to remove by (erased), or an erasure in progress: removing the key
                # in place would leave the vector's bytes in the saved file.
                return _Effect.PURGE
            return _Effect.CHANGED if index.remove(ann_key) else _Effect.NONE
        if state != RepresentationState.ACTIVE or (
            identity_id is not None and identity_state != IdentityState.ACTIVE
        ):
            return _Effect.NONE  # no longer eligible; its REMOVE deals with it
        # The schema requires both for an ACTIVE representation (`active_eligible`, `erasure`).
        assert ann_key is not None
        assert blob is not None
        return _Effect.CHANGED if index.add(ann_key, decode_vector(blob, ndim)) else _Effect.NONE

    # --- settling -------------------------------------------------------------------------

    def _settle(self, outcomes: dict[uuid.UUID, str | None], report: CoordinatorReport) -> None:
        """Record each operation's outcome in one short write transaction.

        The attempt counts are read in their own transaction first, so no read precedes the writes
        in the transaction that commits them (a read-then-write in a deferred SQLite transaction
        can fail with `BUSY_SNAPSHOT` when another writer commits in between, CONTEXT open question
        20). Each UPDATE is guarded by the operation still being `PENDING`.
        """
        now = self._clock()
        applied, failed, retrying = self._uow.write(
            lambda session: self._settle_in_transaction(session, outcomes, now)
        )
        # Do not mutate the caller-visible report inside the retried UnitOfWork callback: a
        # rolled-back attempt may be run again, while this outcome belongs to the committed one.
        report.applied.extend(applied)
        report.failed.extend(failed)
        report.retrying.extend(retrying)

    def _settle_in_transaction(
        self,
        session: Session,
        outcomes: dict[uuid.UUID, str | None],
        now: datetime,
    ) -> tuple[list[uuid.UUID], list[tuple[uuid.UUID, str]], list[tuple[uuid.UUID, str]]]:
        """Settle one coordinator pass in one retriable write transaction.

        Attempt counts are read in this same transaction, after `BEGIN IMMEDIATE`, so every retry
        starts from the current durable state instead of carrying a stale count across attempts.
        """
        repository = IndexOperationRepository(session)
        seen = repository.attempt_counts(list(outcomes))
        applied: list[uuid.UUID] = []
        failed: list[tuple[uuid.UUID, str]] = []
        retrying: list[tuple[uuid.UUID, str]] = []
        for operation_id, error in outcomes.items():
            if operation_id not in seen:
                continue  # deleted meanwhile: superseded by an opposite operation (question 27)
            attempts = seen[operation_id]
            if error is None:
                values: dict[str, object] = {
                    "state": IndexOperationState.APPLIED,
                    "applied_at": now,
                    "failure_code": None,
                    "failure_detail": None,
                }
            elif attempts + 1 >= self._retry.max_attempts:
                values = {
                    "state": IndexOperationState.FAILED,
                    "failure_code": APPLY_ERROR,
                    "failure_detail": error[:500],
                }
            else:
                values = {
                    "not_before_at": now + self._retry.backoff(attempts + 1),
                    "failure_code": APPLY_ERROR,
                    "failure_detail": error[:500],
                }
            settled = repository.settle(operation_id, attempts=attempts + 1, now=now, values=values)
            if not settled:
                continue  # settled by someone else meanwhile
            if error is None:
                applied.append(operation_id)
            elif values.get("state") == IndexOperationState.FAILED:
                failed.append((operation_id, error))
            else:
                retrying.append((operation_id, error))
        return applied, failed, retrying

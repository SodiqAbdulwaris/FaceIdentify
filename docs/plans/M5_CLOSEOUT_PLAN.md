# M5 close-out plan

**Status:** complete: the owner declared M5 complete on 2026-10-21 as of main `a778d81`. Approved by the owner on 2026-10-17; steps 1 to 5 done (2026-10-20); verification checkpoints done (2026-10-21). This plan orders the
remaining M5 work without changing the scope or decisions in
[`M5_PLAN.md`](M5_PLAN.md).

> **Decision 2026-12-21:** This completed plan retains its historical read-only review criteria.
> Current reviews follow the [engineering workflow](../guides/AGENT_HANDOFF.md).

## Goal and boundaries

Close M5 only when every remaining definition-of-done criterion has evidence. Automatic
acceptance remains the owner-approved `buffalo-l-verified-match-v1` policy (threshold 0.45,
margin 0.10, no automatic new identity). This plan does not change a threshold, policy,
model, dependency, specification, or M6 scope.

## Ordered work

### 1. Resolve the active PR queue

1. **Done (2026-10-19):** PR #213 was re-reviewed at its exact head and merged. #175 stays open for M6
   step 2's remaining tests (owner, 2026-10-20); leave #221 open for M6's one-worker-process follow-up.
2. **Done (2026-10-20):** PR #219 was re-reviewed at its exact head (its findings answered), passed
   exact-head CI and merged on the owner's instruction.

**Acceptance criteria:** each PR has an independent read-only review recorded against the exact
head, every review finding is answered, all required CI checks are green on that head, and the
owner authorizes its rebase merge. The two PRs are handled one at a time.

**Progress (2026-10-20):** PR #213 merged on 2026-10-19. Its 2026-10-17 review had found that
`ClientPool.close()` could stop a worker after `execute()` but before `PerceptionClient` attached
and released its shared-memory result; the PR added active-operation draining and a deterministic
shutdown-versus-`represent()` regression before it was re-reviewed and merged. PR #219 merged on 2026-10-20.

### 2. Record the live automatic-acceptance check (TST-057B)

Run the real host with the owner-installed policy file in `local-models/state/policies/`, using an
isolated temporary library. The run must read the installed policy and must not create, replace or
otherwise write it. It proves the recorded version is active, a same-person face is automatically
placed, a different person abstains, and the resulting placement is visible and correctable through
the existing application flow.

**Acceptance criteria:** the provider and fallback, policy version, automatic placement,
stranger abstention, and correction outcome are recorded in an implementation entry and the
TST-057B tracker row. Tests and user data stay isolated from the live library.

**Done (2026-10-20):** PR #219 recorded an isolated real-host check under the installed
policy ([entry](../implementations/2026-10-16-automatic-placement-visible.md)); TST-057B is `PASSING`, confirmed by the
owner on 2026-10-20.

### 3. Add the missing correction end-to-end proof (TST-054)

Extend the existing desktop workflow in `frontend/e2e/workflow.e2e.tsx` with one correction flow.
It must operate through the visible application, then restart or reload and prove the authoritative
placement persists. Keep the existing API and component coverage; this task supplies the missing
end-to-end layer.

**Acceptance criteria:** the new test is deterministic, uses the existing harness and no wall-clock
coordination, and the relevant desktop and frontend checks pass.

**Done (2026-10-20):** the second test in `frontend/e2e/workflow.e2e.tsx` moves, marks "someone new" and confirms faces
through the app and finds them placed the same after a restart ([entry](../implementations/2026-10-20-correction-e2e.md));
TST-054 is `PASSING`.

### 4. Resolve evidence-only tracker rows

1. Review TST-044 against the 48-identity verified operating point and DirectML re-measure. Mark
   it `PASSING` only if the criterion's reproducible-baseline requirement is met; otherwise record
   the exact missing evidence.
2. Record the owner's decision that local-only real-weight evidence closes TST-038 and TST-039.
   The weights remain outside CI; the decision relies on verified provenance and recorded local real
   host evidence rather than pretending CI ran them.

**Acceptance criteria:** each status change cites concrete tests or reports, and no superseded
`BLOCKED` or pre-install wording remains in the active tracker row.

**Done (2026-10-20):** TST-044 reviewed and `PASSING` (reproducible commands, report files and numbers recorded; not `COMPLETE`); TST-038 and TST-039 `PASSING` on local real-weight evidence by owner decision ([entry](../implementations/2026-10-20-m5-evidence-rows.md)).

### 5. Reconcile documentation and issues

After the preceding evidence lands, make one docs-only reconciliation PR covering
`.agents/CONTEXT.md`, `PROJECT_STATUS.md`, `TESTING_IMPLEMENTATION_TRACKER.md`, the relevant M5
plans, the implementation log and a dated implementation entry. It removes only claims that have
become demonstrably stale.

Issue handling is individual: #174 remains open for its documented residual race; #180 and #221
remain M6 work; #173 is closed and #175 stays open for M6 step 2 (owner decisions, 2026-10-20); #183 stays
open as an M8 release blocker; #176 and #181 remain open unless their own criteria are independently met. Verify #66 against its actual UnitOfWork work before deciding whether it is stale.

**Acceptance criteria:** the status documents agree, every retained issue has a current reason,
and no deferred M6 work is presented as complete.

**Done (2026-10-20):** one docs-only PR reconciled the status documents, tracker, M5 plans and the issue reasons ([entry](../implementations/2026-10-20-m5-reconcile-status.md)); TST-031 and TST-032 `PASSING` on cited tests; #66 verified done as scoped. M5 was not yet declared complete then; the declaration followed on 2026-10-21 (see the checkpoints).

## Verification checkpoints

After each implementation PR: run its focused checks, an independent read-only review, and
exact-head CI before a merge request. Before declaring M5 complete: run the applicable full backend
and frontend gates, verify CI on merged `main`, then audit every item in `M5_PLAN.md` section 5.

**Done (2026-10-21):** all checkpoints ran on main `a778d81`: the full backend and frontend gates, the desktop end-to-end test, the debug Tauri build, and all six CI checks green on that sha; the item-by-item audit is the [2026-10-21 update](M5_DOD_AUDIT.md). The owner declared M5 complete ([entry](../implementations/2026-10-21-m5-complete.md)).

## Dependencies and risks

| Dependency or risk | Handling |
|---|---|
| Shared status documents conflict across PRs | Merge and rebase one PR at a time; reconcile status last. |
| Real weights and owner policy are machine-local | Use only ignored local state, isolated temporary libraries, and record real output. |
| Automatic match can be wrong | Keep Evidence, correction, reassignment, split and new-person paths testable; do not alter the approved policy. |
| M6 scope leaks into M5 | Leave #180 and #221 open until the owner approves M6. |

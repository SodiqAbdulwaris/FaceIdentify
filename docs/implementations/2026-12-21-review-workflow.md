# Independent review workflow

- **Date:** 2026-12-21
- **Milestone / tracker IDs:** Review process; no tracker assigned
- **Status:** partial; documentation written, review environment not verified
- **Commits:** PR #356: `docs: permit isolated writable reviews`; `docs: record review workflow PR`;
  `docs: clarify review execution boundaries`; `docs: distinguish inspection and execution`

## What changed

Proposed a single authoritative review procedure in the branch rules and updated active entry,
handoff and teaching references. The [plan](../plans/REVIEW_WORKFLOW_PLAN.md) records the scope,
bootstrap and remaining steps. The rule-change PR must pass the previous review procedure or
actual owner review, not its own proposed rule.

## Why

Strict read-only review restricts useful tests and scratch patch proposals. A Git worktree also
shares repository state, so the owner requested a separate clone and explicit protection for
credentials, private state and tests that execute PR code.

## Decisions

The owner selected writable scratch tests and proposed patches and requested a no-hardlinks clone
with remotes removed and no push credentials. Inspection-only review does not require the verified
PR-code execution boundary, but protects private data and credentials; code execution requires
that boundary and network denial, while only the reviewer may reach its model. A fresh reviewer
checks substantive reviewer-written patches; new commits and diff-affecting base changes require
at least delta review. P0/P1 findings block; only the owner can accept remaining P2/P3 findings.
The owner review alternative remains. The owner confirmed approval is required for each merge;
the 2026-11-09 merge delegation is retained as history. No project decision overrides platform
policy or permits retrying a denied action by another route. Earlier advisory inspections are not
retroactively relabelled.

The owner preferred CLI review to conserve tokens on 2026-10-02 and allowed a fresh read-only
Codex review of Codex-authored changes on 2026-10-16. The earlier reviewer table and superseded
decision are preserved in the branch rules as history. The new procedure supersedes those
reviewer-selection requirements, not the historical results or any platform denial. It does not
certify a particular current reviewer or environment.

## Verification

Temporary local documentation checks confirmed the required review-rule clauses, preserved the
historical reviewer table and 2026-10-16 decision verbatim, and resolved 133 local Markdown links
in the first draft plus five additional links in the feedback changes. `git diff --check` passed.
No application tests were run for this documentation-only change. No reviewer invocation, clone
isolation probe, PR test isolation, runtime, private data or security-policy change is claimed.

## Open issues / follow-ups

The prior denial's cause remains unknown. Clone isolation and fail-closed test setup require
verification in any future review environment. The proposal and its bootstrap review remain open.

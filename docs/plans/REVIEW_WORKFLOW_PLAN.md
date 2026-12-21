# Independent review workflow

**Status:** Written; review-environment verification remains future work. The new procedure takes
effect only after its rule-change PR meets the earlier review procedure or actual owner review and
is merged. The PR cannot review itself under the proposal. The owner explicitly requested a separate clone, protected scratch tests,
fresh review of substantive reviewer-written patches, review expiry, severity gates and one source
of truth. See [branch rules](../../.agents/rules/branches.md) for the complete procedure.

## Goal and scope

Allow independent reviewers to run safe tests and propose patches without sharing the author's Git
state or weakening protection of user data. This is a project review-process change; it does not
alter application guards, platform policy, GitHub rules, owner merge authorization or earlier
policy denials. Inspection-only review remains distinct from execution: the verified PR-code
execution boundary is required only before PR-controlled code or tests run. Network must be
blocked for that code and its descendants; the reviewer may reach only its model. Historical
advisory inspections are not retroactively relabelled.

## Steps and dependencies

1. Specify clone preparation, protected synthetic test preflight, reviewer independence, patch
   ownership, findings, head/base-bound re-review and owner acceptance in the branch rules.
2. Update entry points, active handoff and learning material to point to those rules; retain
   historical records and record superseding decisions where older plans describe the prior rule.
3. Check documentation consistency and applicable checks. Review this PR under the prior procedure
   or owner review, then require exact-head CI and owner authorization before merge.
4. After merge, use the procedure only where its isolation can be established. If execution cannot
   be safely isolated or an action is denied, stop that action and report; do not bypass the denial.

## Decisions and definition of done

> **Decision 2026-12-21:** Independent reviewers may run safe tests and propose scratch patches in a
> separate clone without hardlinks, remotes or push credentials. A fresh reviewer checks a
> substantive reviewer-written patch; any new commit or diff-affecting base change requires at
> least delta review. Only the owner can accept remaining non-blocking findings.

> **Decision 2026-12-21:** The owner confirmed their approval is required for each merge; the
> 2026-11-09 merge delegation remains historical and does not authorize a current merge by itself.

Done means the rule and active references agree, the documentation checks pass, the bootstrap
review and CI are complete and the owner authorizes the merge. Clone or test isolation is not
claimed verified by a documentation change. No tracker ID is assigned to this process change.

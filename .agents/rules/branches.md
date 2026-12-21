# Branch and pull request rules

## All changes go through a branch and a pull request

- **Never commit or push directly to `main`.** Every change is made on its own branch and merged
  through a pull request.
- Start each branch from an up-to-date `main`, with one branch per task. Do not stack unrelated
  work on an existing branch.
- Merge only when every CI check is green. Do not merge your own PR unless the user asked you to.
- PRs are merged with **rebase merge** (the only method enabled), so every small commit lands on
  `main` unchanged, in a linear history. Each commit must therefore stand on its own.
- Delete the branch after merging.

## Branch names

```text
<type>/<short-kebab-description>
```

- `<type>` is one of the commit types: `feat fix docs chore refactor test ci build perf style
  revert`. Use the type of the branch's main change.
- The description is lowercase words joined by single hyphens, describing the job rather than
  the person or date: `feat/identity-merge-service`, `fix/sqlite-busy-retry`,
  `docs/testing-guide`, `test/m1-identity-invariants`.
- Only one `/`. No uppercase letters, underscores, spaces, or leading, trailing or double hyphens.

## Pull requests

- Title in Conventional Commits format, like a commit header.
- The description says what changed and why, how it was verified (commands and results), and
  links the `docs/implementations/` entry.
- Keep PRs small and focused, following the same size guidance as commits
  ([`commits.md`](commits.md)).

## Review: every PR an agent opens, before it is reported ready

The authoritative review procedure is this section. Each agent-authored PR needs an
independent review or the owner's own review; the author is never its only reviewer. If the
owner requests both for a PR, satisfy both. PRs opened by humans may use the same process.
Owner authorization to merge remains separate from a review verdict. Every required CI check
must pass on the current head before an authorized rebase merge.

> **Decision 2026-12-16:** The owner's actual review is an alternative to independent review.
> **Decision 2026-12-21:** The owner approved writable independent review in a separate clone,
> subject to the isolation, test, finding and re-review requirements below. This changes project
> procedure, not platform or security policy. It takes effect only after this rule-change PR
> satisfies the earlier review procedure or actual owner review and is merged; it cannot approve
> itself under this procedure.

### Owner review

The owner inspects the actual changes and relevant checks, explicitly states a verdict and names
the reviewed head. An agent's verdict is not the owner's. Record the verdict in an authorized
location. A new commit or a base change affecting the diff requires at least review of the delta;
material changes require the owner to review those changes again. Record a current-head owner
verdict; an independent delta review may inform it but is not the owner's verdict. Confirm current
CI before merge.

### Independent review and scratch isolation

- Use a reviewer who did not author the change, in a fresh context. Give the reviewer the task,
  exact base and head, diff, rules and relevant specs, not the author's reasoning or self-assessment.
  A different context or the same model does not guarantee independent judgment; record limitations.
- Prepare a separate disposable **clone**, not a Git worktree, from authorized repository data.
  Clone with `--no-hardlinks`; do not use shared object alternates. Verify its base and head, remove
  all remotes before the reviewer runs, and provide no push credentials. The author checkout and its
  refs, hooks, configuration, uncommitted and ignored files must not be altered by the review.
- A trusted preparer may refresh the needed refs through an authorized channel before the review.
  Create the clone without checking out PR code, remove and verify all remotes, control inherited
  Git configuration and hooks, then check out the exact head detached and verify the recorded base,
  head and initial state. Verify the clone has its own Git directory and no shared alternates.
  Preparation failure means no qualifying review; retain evidence and do not guess around a denial.
- Removing a remote or using a clone does not isolate credentials, filesystem access, hooks,
  processes or network. Before running the reviewer or PR code, establish and verify execution
  permissions that prevent access to private data and push credentials and constrain writes to the
  scratch environment. Inherited credentials, global Git configuration and hooks must not restore
  access. If the required isolation cannot be established, do not run the code there; report the
  restriction. Do not present a clean `git status` as proof that other files were protected.
- A reviewer may inspect the change, run permitted tests, write generated scratch files and propose
  a patch **in the clone**. They do not edit the author's checkout or PR branch, push, merge or
  publish on the author's behalf. The author decides whether to apply a proposed patch.
- Never expose or upload real user photos, biometrics, databases, indexes, models, libraries,
  private results or secrets. Use synthetic fixtures. Do not remove or reset unowned directories,
  worktrees, processes or state. Do not retry or route around a previously denied action through
  another command, permission, tool, clone or agent. Stop and report the denial.

### Running tests during review

Tests execute the PR's code. Before running them, configure dedicated synthetic test directories
for every library, database, runtime, model, index, cache, temporary and application-state path the
test can use. Verify those paths resolve inside owned scratch space. Use the operating-system or
environment boundary to prevent access to live profiles, credentials and private data; changing
environment variables alone is not proof of isolation. No real user library may be selected.

After verifying the execution boundary, but before running the remaining PR tests, use a controlled
synthetic negative preflight to check that missing or invalid test-specific configuration fails
closed **before access** rather than falling back to a real default or saved profile. The preflight
itself executes code and must use the verified boundary. Do not probe by opening or modifying a live
library. Check spawned processes and desktop components separately if they resolve paths differently.
If the relevant paths or fail-closed behavior cannot be verified, do not run those tests; record them
as not run. This preflight does not prove untrusted code cannot escape an inadequate sandbox.
Observe applicable platform restrictions.

### Findings, review records and expiry

The review record names the reviewer and independence, base and head, scope, findings with severity
and file/line, tests and actual outcomes, tests not run, limitations, and scratch modifications or
patches. Record only sanitized information; no private data or local secret paths. Record the review
on the PR with explicit authorization to post, or retain a local record while posting is unauthorized;
do not claim the PR ready until required review recording is complete.

Classify findings by impact: P0/critical is imminent or widespread severe harm; P1/high is material
security, privacy, data-loss or correctness risk; P2/medium is a scoped functional or reliability
defect; P3/low is a minor defect, documentation issue or nit. Include evidence and uncertainty;
classification does not turn unverified behavior into a pass.

- **P0/critical and P1/high** findings, including exploitable in-scope security or privacy defects,
  block merge until fixed and independently rechecked. Unclassified potential blockers stay open.
- **P2/medium and P3/low or nits** must be fixed or explicitly accepted by the owner, with the
  affected head, impact and rationale recorded. An agent or reviewer cannot accept residual risk
  for the owner. An owner decision cannot override platform policy, a spec, or required CI.
- Address every finding; do not silently drop a disagreement. The author applies fixes on the PR
  branch. A fresh reviewer who authored neither the PR nor a substantive reviewer-written patch
  checks that patch after application. Review evidence covers the code actually inspected, not the
  patch alone.
- A review is valid for its recorded base and head. Any new commit requires at least an independent
  delta review, including affected prior findings; a base change that changes the diff does too.
  Material changes need the appropriate fuller re-review. Record the new base, head and verdict;
  prior CI or approval does not automatically cover the new head.

A failed, denied or incomplete reviewer run is not a review. Preserve its result and limitations;
do not relabel earlier advisory inspections as qualifying reviews. The owner's own review remains
available under the rule above, without claiming an independent review or bypassing a denial.

## Enforcement

| Where | What |
|---|---|
| `.githooks/pre-commit` (local) | Rejects commits on `main` (except the repository's first commit) |
| `.githooks/pre-push` (local) | Rejects pushes to `main` and badly named branches |
| `.githooks/check-branch-name` | The single definition of the naming pattern, used by the hook and CI |
| CI `Branch name` job | Rejects PRs from badly named branches |
| GitHub ruleset (`.github/rulesets/main.json`) | Server side: no direct pushes, force-pushes or deletion of `main`; merges need a PR with all required checks passing. No bypass actors. |

Enable the local hooks once per clone with `git config core.hooksPath .githooks`. Never bypass
them with `--no-verify`.

**Only exception:** the repository's very first commit, which creates `main` before any PR is
possible. `pre-commit` allows it automatically, because `HEAD` does not exist yet. Pushing it
needs the user's explicit permission and a one-off `--no-verify` to get past `pre-push`, and it
happens before the ruleset is applied. After that, `main` changes only through pull requests.

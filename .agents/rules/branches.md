# Branch and pull request rules

## All changes go through a branch and a pull request

- **Never commit or push directly to `main`.** Every change is made on its own branch and merged
  through a pull request.
- Start each branch from an up-to-date `main`, with one branch per task. Do not stack unrelated
  work on an existing branch.
- Merge only when every CI check is green. Every merge requires the owner's explicit authorization.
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

> **Decision 2026-12-16:** The owner may personally review an agent-authored PR as an alternative
> to independent review. This does not make the review independent or override platform policy.
> **Decision 2026-12-21:** The owner approved writable independent review in a separate clone,
> subject to the isolation, test, finding and re-review requirements below. This changes project
> procedure, not platform or security policy. It takes effect only after this rule-change PR
> satisfies the earlier review procedure or actual owner review and is merged; it cannot approve
> itself under this procedure.
> **Decision 2026-12-21:** The owner confirmed approval is required for each merge. The
> [2026-11-09 merge delegation](../../docs/implementations/2026-11-09-resume-and-delegation.md)
> is preserved as history and does not authorize a current merge by itself.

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
  processes or network. Protect private data and push credentials during every review; inherited
  credentials, global Git configuration and hooks must not restore access. Constrain reviewer writes
  to owned scratch space. Do not present a clean `git status` as proof other files were protected.
- An **inspection-only** review does not execute PR code, tests, hooks, filters, text conversion,
  build scripts or other PR-controlled executables. It does not require the verified execution
  boundary specified for PR code below, but still requires the separate clone and private-data and
  push-credential protections above. If an inspection operation could execute PR-controlled code,
  disable that execution or treat the operation as code execution and apply the boundary below.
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

Before executing any PR-controlled code, test, hook, filter or descendant process, establish and
verify an execution boundary that blocks its network access, including loopback. It must also prevent
access to live profiles, private data, credentials and the reviewer's model connection or its
credentials. The reviewer may use only the network access needed to reach its model; PR code and
tests must not inherit that access or credentials. Verify the separation with controlled synthetic
probes in the same execution boundary. If it cannot be verified, do not execute the code or tests;
record the limitation. Do not evade a denial. Tests that require network access remain unrun unless
their contract can be tested without network; a reviewer model connection is not an exception for
PR code or tests.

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

### Historical decisions and reviewer table (superseded)

The following decision and table are preserved verbatim as history, not as current reviewer
authorization or evidence that an environment works today. The current procedure above governs.
Prior failures and policy denials remain in force; this historical table does not authorize retries
or a different route around a denied action.

> **Decision 2026-10-16:** (delegated by the owner: "I'll leave all other decisions to your recommendations") Codex may author changes when Claude Code is out of usage; a fresh read-only Codex run counts as the independent review of a Codex-authored PR, as above. Source: [`docs/guides/AGENT_HANDOFF.md`](../../docs/guides/AGENT_HANDOFF.md).

| Reviewer | Status | Read-only invocation |
|---|---|---|
| Codex CLI | **Approved** (used on PR #2 and PRs #15 to #18) | `codex exec -s read-only -C "$dir" -o "$result" - < "$prompt"`. Re-probed 2026-09-30: asked to create a file, append to `README.md` and run `git commit`, all three were refused (access denied, `index.lock` permission denied) and the worktree stayed clean |
| Subagent | **Approved, but the owner prefers a CLI reviewer to save tokens (2026-10-02); use it only if no CLI reviewer works** (used on PR #2, final review) | A fresh-context subagent without edit tools, told to work only in `$dir`. It may still have a shell, so this is *detected*, not sandboxed: check `git -C "$dir" status --short` **and** the author's own `git status` afterwards |
| Antigravity CLI (`agy`) | **Approved by the owner 2026-10-02** ("use a CLI agent for reviews, not a subagent, to conserve tokens"); the 2026-09-30 probe below still applies, so put the diff in the prompt and treat its output as advice from a reviewer that cannot be shown read-only (the disposable worktree is the safety). Probed 2026-09-30: | `agy --sandbox --mode plan -p` does not make a usable read-only reviewer: headless, it auto-denies every shell command (so it cannot run `git diff`); its file-write tool created a file in its own scratch directory (`~/.gemini/antigravity-cli/scratch`), which is also its workspace rather than the current directory, so it could neither see the worktree nor be shown unable to write to it; and a read-only question hung. Retest if a release documents a workspace flag and a real read-only mode. **Re-probed 2026-10-02 with Antigravity CLI 1.2.14 (`--add-dir`, `--mode plan`): headless `agy -p` produced no output even for a trivial prompt ("a tool required the `command` permission that headless mode cannot prompt for"); the only remedy offered is `--dangerously-skip-permissions`, which approves every tool including writes, so it was not used. Not usable as a reviewer unless the owner allows that flag or a read-only allow-rule is found** |
| OpenCode CLI | **Approved by the owner 2026-10-02** (same instruction); use the strict configuration (`bash` of `deny`, edit/write/webfetch denied) and supply the diff in the prompt, in a disposable worktree. Probed 2026-09-30: | `--agent plan` only selects an agent and is not a sandbox. With `OPENCODE_CONFIG_CONTENT='{"permission":{"edit":"deny","write":"deny","webfetch":"deny","bash":{"*":"deny","git log*":"allow","git diff*":"allow","git show*":"allow","git status*":"allow"}}}'` it refused a file write, an append and a commit and had no edit tool. Two gaps stop approval: a `git diff --output=<file>` would match the allowlist and writes a file (a `bash` of `deny` is the safer configuration, with the diff supplied in the prompt), and that stricter configuration could not be verified because its free tier began refusing non-interactive use ("can only be used from within OpenCode") |
| Cursor CLI (`agent`) | Not yet approved | Not installed on the current machine (only the editor's `cursor` launcher is, and it is not the agent CLI). Identify and test its read-only flag first |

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

# Engineering workflow

[AGENTS.md](../../AGENTS.md) is the shared entry point. Use this guide when starting a new
checkout, splitting work across agents, or handing off a change.

## Set up and find the right layer

From a fresh checkout, install only what you need. Python and Node versions are in
[`.python-version`](../../.python-version) and [`.nvmrc`](../../.nvmrc).

```powershell
uv sync --locked
npm ci
```

| Area | Where to start |
| --- | --- |
| Behavior and architecture | [Product contracts](../specs/) and [project status](../plans/PROJECT_STATUS.md) |
| API and backend | `backend/api/`, `backend/app/`, `backend/infrastructure/`, `tests/` |
| Inference and evaluation | `backend/ml/`, `evaluation/`, [evaluation protocol](../strategy/ML_BENCHMARKS_AND_EVALUATION_PROTOCOL.md) |
| Web UI and API client | `frontend/src/`, especially `features/` and `api/` |
| Desktop and installer | `desktop/src-tauri/`, `packaging/`, [installer workflow](../../.github/workflows/installer.yml) |

Use the [development profile walkthrough](learning/00-start-here/07-run-it-and-see-it-work.md)
to exercise the app with synthetic inputs and dedicated library and state paths.

## Assign work and keep it moving

1. Give the task an observable outcome. For cross-layer changes, agree on contracts, ownership
   and integration order first. For example, agree on request and response shapes before assigning
   API and UI slices. Identify the owner of generated types and migrations.
2. Give each worker a starting ref, owned files or component, dependencies, expected behavior,
   relevant checks and a return format. Parallelize independent work. Use separate branches and
   worktrees for concurrent writers. Assign one editor at a time to shared files.
3. Give reviewers the task, base, head, diff and relevant contracts. Ask for file and line,
   impact and evidence for each finding. Reviewers can propose patches. The integration owner
   decides what to apply and requests a fresh look at substantive changes.
4. Have one integration owner assemble the result in dependency order. Reconcile contracts,
   regenerate affected artifacts, resolve overlaps and exercise the assembled workflow. When a
   worker or reviewer is unavailable, continue eligible work and record the gap.

Use the issue, PR or session summary for the handoff.

```text
Goal and acceptance checks:
Base and branch/head:
Owned files and shared contracts:
Changes or findings:
Checks run and results:
Open gaps and next owner:
```

## Choose checks that match the change

| Change | Start here |
| --- | --- |
| Python | `uv run pytest path/to/test.py -q`, `uv run ruff format --check .`, `uv run ruff check .`, `uv run mypy` |
| API contract | Relevant contract tests, `npm run generate:api`, then typecheck and review the generated diff |
| Web UI | `npm run typecheck`, `npm run lint -- --deny-warnings`, `npm test`, `npm run build` |
| Tauri or cross-layer workflow | The Desktop shell job in [CI](../../.github/workflows/ci.yml), including Rust checks and `npm run test:e2e` |
| Scratch MCP adapter | `uv sync --project tools/faceidentify_mcp --locked`, then `uv run --project tools/faceidentify_mcp pytest tools/faceidentify_mcp/tests -q` |
| Installer | The [installer workflow](../../.github/workflows/installer.yml) and a dedicated scratch install when needed |
| Recognition or performance | Synthetic regressions first. Follow the [evaluation protocol](../strategy/ML_BENCHMARKS_AND_EVALUATION_PROTOCOL.md) for measured claims. |

To check the frontend and real backend together with generated images and stand-in model files,
run this from the repository root after setup.

```powershell
npm run test:e2e --workspace frontend -- e2e/workflow.e2e.tsx e2e/setup.e2e.tsx
```

These tests use a simulated DOM and replace native shell calls. Use the Windows desktop checks
when the native shell or installed app is in scope.

Use the [testing guide](TESTING_GUIDE.md) for fixtures and the pinned FFmpeg setup. Run the checks
for the affected boundaries and add a regression test when existing coverage misses the failure.
For measured claims, record the workload, build, baseline, relevant model, provider or hardware,
and limitations. Synthetic results exercise behavior. Real-world quality and performance claims
need evidence on the intended workload.

Use the [scratch MCP](FACEIDENTIFY_MCP_SANDBOX.md) to check packaged backend readiness, setup
and synthetic processing in a dedicated session. Use frontend and desktop checks for UI and
shell behavior. Record owner testing of the installed app as separate acceptance evidence.

## Review and integrate

- Ask a teammate, fresh agent session or the owner who did not write the change to review
  material changes. The reviewer inspects the diff and can run the relevant tests, builds
  and smoke checks. Have them target the acceptance checks and likely failure cases, and
  reproduce important claims when practical. Record base and head, findings, executed checks,
  results and gaps. Recheck material changes after review.
- Give reviewers their own checkout and writable scratch outputs. For trusted project code,
  set dedicated synthetic library and state paths before execution and verify the process uses
  them. Run untrusted code in CI or an isolated runner with access limited to the needed
  files, test endpoints and credentials. A Git worktree or clone alone provides no access
  isolation. If a check cannot run safely, record the gap and continue with permitted checks.
- Before removing an owned worktree, check for local changes and linked directories. A Windows
  junction may point at a live library or model state. Preserve pending work and shared data.
- Record the change, why it matters, checks and remaining risk in the PR. Resolve material
  findings, confirm required checks and resolved threads on the current PR, then rebase-merge
  with the owner's authorization. When a later commit or base update materially changes the
  reviewed diff, re-run affected checks and have a fresh reviewer or the owner review that delta.

Name the branch for the change using a work type and a lowercase description. The allowed
types are `feat`, `fix`, `docs`, `chore`, `refactor`, `test`, `ci`, `build`, `perf`, `style`
and `revert`. For example, use `test/image-import-restart` for a regression test.

[Local Git hooks](../../.githooks/) provide early feedback when enabled with
`git config core.hooksPath .githooks`. CI runs the same branch and commit checks. The
[main ruleset](../../.github/rulesets/main.json) lists required checks.

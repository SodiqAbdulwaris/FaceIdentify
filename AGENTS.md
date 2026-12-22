# FaceIdentify

Windows desktop face memory. React and TypeScript run in Tauri, backed by FastAPI and one
persistent ONNX Runtime worker. SQLite is authoritative. USearch is a rebuildable index.

## Start with the task

- Check the working tree and current branch. Read the affected code, tests and
  [product contracts](docs/specs/) as needed. Use [project status](docs/plans/PROJECT_STATUS.md)
  for orientation and GitHub for current issues, PRs and checks.
- Keep changes focused and preserve work you don't own. Make reversible implementation decisions
  and keep moving. Ask when a material product, compatibility or data-handling decision needs the
  owner's input. Include a recommendation.
- Use the [engineering workflow](docs/guides/AGENT_HANDOFF.md) for setup, delegation, verification,
  evaluation and integration. A single agent can do the work end to end. Split independent work
  when delegation is available and worthwhile.

## Build and verify

- Use `uv sync --locked` and `npm ci` for the layers you need. Start with focused tests, then
  verify affected boundaries through the normal app entry points. Use the
  [testing guide](docs/guides/TESTING_GUIDE.md) and [CI](.github/workflows/ci.yml) for commands.
- Use synthetic fixtures and dedicated scratch app state. Keep real media, biometrics, model
  weights, libraries, private evaluation results and credentials out of Git, PRs and agent prompts.
  Obtain authorization before running against live data or hardware.
- Report checks you ran, their results and important gaps. Document durable decisions in the
  relevant spec or guide and leave task progress in the issue, PR or handoff.

## Deliver

- Use a task branch named for the change, such as `fix/camera-preview-stall` or
  `feat/image-import`. Use focused Conventional Commits and a pull request.
- Review in proportion to risk. Request a fresh reviewer for material behavior, persistence,
  recognition, privacy or release changes. Reviewers can run relevant checks in scratch
  space. Record findings, results and gaps.
- Resolve blocking findings and confirm required checks for the current PR head. The repository
  uses rebase merges. Get the owner's authorization for each merge.

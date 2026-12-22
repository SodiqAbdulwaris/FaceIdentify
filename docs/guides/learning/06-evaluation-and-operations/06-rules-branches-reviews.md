# Evaluation 06 Rules, branches and reviews

[AGENTS.md](../../../../AGENTS.md) is the shared entry point. The
[engineering workflow](../../AGENT_HANDOFF.md) shows how to divide work, review changes and
verify the assembled result.

## Follow a change through review

1. Start from the current target branch. Check for existing work before creating your task branch.
2. Keep the diff focused. Use a Conventional Commit and put the outcome and verification in the PR.
3. Check the behavior at its normal entry point. For a cross-layer change, a green component test
   is only part of the evidence. Check how the components work together.
4. Review the current diff. For material changes, ask someone who did not write it to check the
   affected contract and failure cases. Inspecting a diff and running tests require different
   access. Use the [execution guidance](../../AGENT_HANDOFF.md#review-and-integrate).
5. Address material findings and check CI on the current head. Rebase merges require the owner's
   authorization.

## Try the branch check

From Git Bash at the repository root:

```bash
sh .githooks/check-branch-name docs/learning-guide
sh .githooks/check-branch-name fix/camera-preview-stall
sh .githooks/check-branch-name Feature/Bad_Name
```

The first two succeed. The third exits with an error. The pre-push hook and CI use this script.

## Related files

- Previous [Real model run](05-real-model-run.md) and next [Milestones and decisions](07-milestones-tracker-decisions.md)
- [Git and pull requests](../01-basics/tools/05-git-and-pull-requests.md)

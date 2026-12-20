# Learning guide: blocked independent review

- **Date:** 2026-12-14
- **Milestone / tracker IDs:** Development workflow documentation
- **Status:** partial; guide written, review policy cause unresolved
- **Commits:** See the associated pull request.

## What changed

Added a beginner-friendly lesson on the application, development workflow, independent review,
the recorded policy denial, evidence limits and safe next steps. Linked it from the learning index,
context and status. No application behavior, configuration or protections changed.

## Why

The owner requested an accessible explanation of the review blocker without claiming a resolution
or exposing private diagnostic material.

## Decisions

The two observed failures are described separately. Similar upstream reports are context, not
evidence of the same cause. Examples are invented; raw logs and local diagnostic paths are omitted.

> **Decision 2026-12-16:** The owner approved personal review as an alternative to independent
> review, subject to the current branch rules. The historical independent-only examples are
> retained with superseding decision notes. Support closed the case without identifying the
> denying rule or confirming a fix; this decision does not change Codex platform policy.

The rebase onto the merged setup and accessibility work retained both status entries and added
decision notes beside the historical independent-only context and status statements.

## Verification

Local Markdown links in the lesson, learning indexes and this entry resolved; `git diff --check`
passed. Application tests were not run for this documentation-only change. Independent review and
CI are separate gates; do not assume either passed from this entry.

## Open issues / follow-ups

The controlling policy and cause remain unknown. Obtain a qualifying review under the current
branch rules and current required checks before reporting the PR ready. Do not send diagnostic
messages externally without authorization or route around a denial.

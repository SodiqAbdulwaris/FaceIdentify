# Accessible labels for split selection

- **Date:** 2026-12-15
- **Milestone / tracker IDs:** Continuation section 4, review experience and accessibility
- **Status:** partial; focused change verified, wider accessibility work remains
- **Commits:** See this PR.

## What changed

On a person's appearances, each split-selection checkbox includes the source name and its
appearance number in its accessible name. The visible label and the split request are unchanged.
The number distinguishes appearances even when source names repeat. Numbers describe the current
loaded list, and can change if that list changes.

## Why

Each checkbox previously had the same accessible name, leaving a screen-reader user unable to
identify the face selection by source. The product requirements support correcting and splitting
identities (section 11); the split API accepts selected occurrences (API and Contracts, section 8.2).

## Decisions

This is a targeted accessibility correction to an existing control, not the planned Review redesign.
No recognition decisions, data, thresholds, API contracts or dependencies were changed.

## Verification

- A synthetic regression test failed against the previous component because the source and appearance
  number were absent. With the change, the focused file passed: 8 tests. It checks two appearances
  with the same source name, Tab and Space selection, and the submitted occurrence ID.
- `npm run typecheck`, `npm run lint -- --deny-warnings`, `npm test`, and `npm run build` passed.
  The full test run reported 4 wrapper tests and 274 frontend tests. npm emitted an unknown-config
  warning for the lint flag, while the invoked oxlint command included `--deny-warnings`.
- `npm ci --ignore-scripts` reported 21 dependency audit findings (10 moderate, 10 high, 1 critical);
  dependencies were not changed or independently assessed here.

## Open issues / follow-ups

This does not establish screen-reader output, visual focus contrast, complete keyboard traversal,
installed-app behavior, or accessibility of the broader Review and conflict workflows. Those checks
and the Penpot-led redesign remain open. CI and independent review are tracked on the PR.

# Synthetic setup keyboard retry

- **Date:** 2026-12-13
- **Milestone / tracker IDs:** M8 setup
- **Status:** synthetic frontend verification; desktop accessibility remains open.

## What changed and why

A frontend test tabs to the model research-terms checkbox, activates it with Space, tabs to Download, activates it with Enter, observes a scripted failure, and retries with Enter. The scripted backend then reports models installed. The test uses no real models or network and does not accept terms on a user's behalf.

## Verification

The focused check and all 22 setup-screen tests passed. Frontend typecheck and strict lint passed. An initial lint command failed because the warnings flag was supplied twice; the workspace's normal lint command passed.

## Open issues / follow-ups

This simulated DOM test does not establish packaged WebView keyboard focus visibility, real network recovery, actual screen-reader announcements, or WCAG conformance. A real same-process download retry, full keyboard traversal, rendered contrast and clean Windows installer lifecycle remain open.

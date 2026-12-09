# Camera faces branch audit

- **Date:** 2026-12-07
- **Milestone / tracker IDs:** M7
- **Status:** partial; branch only, no pull request identified
- **Commit:** `fix(web): show camera faces, place them, and box tall photos right` (on `fix/camera-faces-on-screens`, not on `origin/main`)

## What changed

The branch exposes kept camera face crops in observation briefs, uses them on identity and search
screens, allows placing an unresolved camera face from history, and corrects face-box positioning on
tall pictures. The existing commit had no implementation entry or context update.

## Why

Camera visits had missing pictures or empty tiles; unresolved camera faces could not be placed from
history, and face boxes could be misplaced on tall pictures.

## Decisions

This record describes the existing branch only. It does not assert that the change is merged.

## Verification

- `uv run pytest -q tests/integration/test_api_cameras.py -k test_a_camera_face_placed_under_a_person_is_shown_by_its_kept_picture`: 1 passed, 21 deselected.
- `npm test -- --run src/features/cameras/CamerasPage.test.tsx src/features/identities/IdentityPage.test.tsx src/features/source/SourcePage.test.tsx`: 3 files and 54 tests passed; npm warned about its interpretation of `--run`.

## Open issues / follow-ups

The changes have not been checked visually in the desktop app or with a live camera in this audit.
No pull request was found for this branch. The full test gates were not run for this audit.


## Review and fixes — 2026-12-09

The independent review found that resolving an unrecognised camera face created an image occurrence without the original sighting time; history then placed it under the wrong day. Camera resolutions now retain the observation's frame and timestamp in a track occurrence, and the identity page shows the sighting time. The integration regression resolves a synthetic camera face and deletes its history by its actual timestamp. Existing image-resolution behavior remains unchanged.

Camera crop queries are cancelled and removed after identity forgetting and camera history deletion, including deletion with the camera. A synthetic regression verifies a late in-flight crop cannot repopulate the cleared cache. The UI no longer says a low score proves a different person or promises future recognition.

The four findings came from an independent read-only subagent after the prescribed CLI reviewer failed to access the Windows sandbox. The original reviewer worktree was clean. Targeted frontend tests, typecheck, lint, Python lint/format and mypy passed; the full camera integration test set had one environment-dependent failure because the pinned FFmpeg runtime was unavailable. Further independent review of the fixes and exact-head CI are required. No recognition policy or user library data was changed.

The independent re-review found that removing a query did not clear a mounted observer. Crop queries are now reset before removal, and synthetic tests exercise both an active observer and a mounted camera-history view when its refresh fails. Focused tests, frontend typecheck and lint passed; independent confirmation and exact-head CI remain.

A further review caught that resetting all crop queries also hid unaffected visits. Active crop observers now refetch after reset; inactive entries are removed. A mounted two-visit test deletes one visit and confirms the other crop returns, and the failed-refresh and in-flight cancellation regressions continue to pass.

A synthetic correction test verifies that an invalid camera observation without a sighting time is refused before creating or assigning an identity.

Desktop CI exposed end-to-end expectations that still used the pre-camera source-count wording. Updated those exact expected strings to match the camera-inclusive UI; all workflow assertions remain in place.

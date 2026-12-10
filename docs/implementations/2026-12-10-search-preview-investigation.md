# Exact search preview investigation — 2026-12-10

The owner requested fixing the missing search-result face tiles. Native path search passes only a path to the backend and supplies no image URL to the result. Camera search captures and searches one frame without returning the frame; the live preview can be a different frame. No application behavior was changed.

The proposed opt-in, bounded and orientation-correct in-memory preview must come from the same input bytes, leave the library unchanged, carry no image metadata, be released with the result and retain existing path and size controls. The camera plan explicitly says the search frame is not kept and the API contract describes the response, so approval to amend the spec and plan was sought and subsequently granted on 2026-12-10. Synthetic coverage must verify the exact input and cleanup; no real photographs are needed.

The owner requested a full reviewable plan. Expanded the existing calibration plan with the proposed opt-in contract, exact picture/camera flows, privacy and lifecycle, limits, error handling, testing and sequencing. This is a proposal; no API/spec or application behavior was changed.

Owner feedback requested full-resolution face crops from the exact detector input pixels, explicit crop bounds and failure behavior, and a clear MCP authorization boundary before any spec change. The revised plan supersedes the earlier whole-image preview proposal. Existing boxes were verified as normalized fractions; the current MCP server has a fixed tool list and no face-search or generic HTTP tool. No code or specification was changed; owner review of the revised proposal remains.

Owner requested a 32 KiB base64 per-crop budget, `limit` only after 32 faces, and precise framing matching the current tile. The plan now records square-window geometry, clipping and placement metadata for themed empty edges, no backend upscaling, noisy-image tests, and the direct-backend capability tradeoff as a pending decision. This is plan-only and still awaits final approval.


## Implementation and verification — 2026-12-10

The owner approved the final crop budget, square framing and local backend capability boundary. Updated API section 12.2 and the M7 plan. `include_crops=true` on picture or camera search returns face-indexed, bounded JPEG crops generated from the same oriented pixel array supplied to detection, without a second path read or camera capture. Default responses omit crops. Crop failures and the 32-face limit leave recognition results intact. The first 32 crops are individually capped at 32 KiB of base64, downscaled only, and carry placement for clipped square-window edges. Responses with crops use `Cache-Control: no-store`. The MCP tool list remains unchanged and its filtered-output test injects a crop sentinel. The app displays each crop by face index, supports clearing results, and revokes object URLs. Recognition policy and user data remain unchanged.

Synthetic validation: 10 focused crop, opt-in, concurrent-search, orientation, log-capture, camera and no-persistence tests passed; 42 search/crop tests passed in a wider selected backend run. All 270 frontend tests passed, including native/camera display, clearing and late-result handling; the MCP stdio suite passed 15 tests, and six generated-contract tests passed. Whole-repository Ruff lint, formatting and mypy passed; frontend typecheck, lint and build passed. `git diff --check` passed. Checks use synthetic media; real camera or desktop visual appearance has not been verified. The full backend suite and desktop rebuild were not rerun during the initial implementation; the separate-target desktop build is recorded below. The worktree remains based on an older main and retains substantial existing uncommitted work.

## Restart and commit preparation — 2026-12-10

Confirmed no active library jobs, built a debug desktop into a separate target directory, closed the previous desktop normally and started the rebuilt app with the same library and local state. Its window and local backend listener were observed; the authenticated readiness and visual flows were not exercised. The standalone staged snapshot passed 16 focused backend and OpenAPI tests, 19 focused frontend tests and TypeScript checking. The existing wider uncommitted changes and private evaluation records remain outside the commit.

The owner confirmed that face tiles appear correctly for both picture and camera searches in the running app. This is a reported visual check, not an independent recognition accuracy measurement.

Independent review identified a stale camera-result lifecycle and missing opt-in camera evidence. Camera search results now clear on search-cache invalidation or removal, including in-flight results; the UI test covers repeated invalidations and object URL revocation. A synthetic opt-in camera test verifies a single frame capture, identical pixels at detection and cropping, and an unchanged library snapshot. The MCP suite mentioned above was run in the larger development worktree; the MCP bridge is not part of this standalone change and its boundary must be checked again when the bridge is integrated.

The first full CI backend run passed its tests but missed one crop-size exhaustion branch in the 100% coverage gate. Added a synthetic test for a crop that remains too large after every retry; the scoped crop module now reaches full statement and branch coverage.

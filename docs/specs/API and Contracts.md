# API & Internal Contracts

## 1. Purpose

This document defines the application-facing and internal contracts for the local visual identity and face-memory desktop application.

It translates the product, domain, system, and implementation architecture into explicit boundaries between:

- React and FastAPI
- FastAPI routes and application use cases
- application services and persistence
- FastAPI and the ML worker
- application code and filesystem storage
- application code and the vector index
- persistent jobs and their executors
- runtime/model management and ML execution
- mutable user settings and immutable processing configuration
- SQLite transactions and external side effects

This document is an implementation contract.

It should be treated as authoritative for API shape, subsystem responsibilities, ownership boundaries, and cross-component behavior unless superseded by a later documented architectural decision.

---

# 2. Core Contract Principles

The following rules apply throughout the system.

## 2.1 Query is not ingest

Searching with an image must not create persistent memory merely because the system recognizes a face.

```text
Query
→ reads existing memory
→ ephemeral computation
→ no Source
→ no Observation
→ no Evidence
→ no Identity mutation
```

Persistent state is created only through explicit ingest, import, processing, correction, or memory operations.

---

## 2.2 Model output is evidence, not truth

ML output does not directly create authoritative identity truth.

```text
ML output
    ↓
RecognitionAssessment
    ↓
Identity reasoning
    ↓
authoritative domain decision
```

The ML worker never independently creates:

- Person
- Identity
- IdentityAssociation
- Evidence
- semantic memory

---

## 2.3 SQLite is authoritative

SQLite owns authoritative relational state.

USearch, caches, thumbnails, temporary artifacts, runtime caches, and other reconstructible state are derived.

Deleting the ANN index must cause temporary search degradation, not memory loss.

---

## 2.4 Jobs are not transactions

A long-running processing operation may contain many short transactions.

```text
Job
├── compute
├── transaction
├── checkpoint
├── compute
├── transaction
├── checkpoint
└── ...
```

No transaction should remain open across expensive media or ML processing.

---

## 2.5 REST is authoritative

WebSocket messages provide live notifications.

They are not authoritative application state.

On reconnection, sequence gaps, or uncertainty, the frontend refetches state through REST.

---

> **Agent design 2026-10-12 (a defect fix; awaiting the owner's confirmation, not yet a decision):** the web view is a
> different origin from the loopback server, so the host answers CORS for exactly the origins the shell names
> (`--allow-origin`; the packaged app's origins, and the Vite dev server in a debug build only): no `*`, no
> credentials, and a preflight is answered before the launch-capability check while every real request still
> needs the capability. With none named there are no CORS headers.

# 3. API Versioning

Application API routes use:

```text
/api/v1/
```

Health probes remain outside the versioned application API:

```http
GET /health
GET /readiness
```

`/health` answers whether the backend process is alive.

`/readiness` answers whether required application capabilities are sufficiently initialized.

The application may be usable in a degraded state when reconstructible capabilities such as ANN search are unavailable.

> **Decision 2026-11-14 (delegated decision, reversible by the owner):** while the library is open,
> the `state` in the `/readiness` answer is derived from the `capabilities` in the same answer, at
> the moment of the answer: `DEGRADED` when any capability is `DEGRADED`, `UNAVAILABLE`, `FAILED`
> or `STOPPED`, otherwise `READY`. `NOT_STARTED` (a worker that starts on first use),
> `NOT_CONFIGURED` and a provider or device name do not degrade it. Both states serve requests.
> `INITIALIZING`, `FAILED` and `SHUTTING_DOWN` are the backend's own and are reported as they are.
> So models installed or a recognition mode chosen after the start make the state `READY` without
> a restart, and a capability lost during the run makes it `DEGRADED`.

---

# 4. REST Resource Structure

> **Decision 2026-12-09:** The owner approved a compatible system FFmpeg/ffprobe pair for camera and video; when no compatible system or verified bundled/local pair is available, the pinned LGPL package may be downloaded on demand over HTTPS, checksum-verified, and installed locally. Network cameras remain unsupported.

> **Decision 2026-12-11:** The owner approved an explicit Retry control and local API endpoint for
> FFmpeg recovery after the automatic repair budget is exhausted. `POST /api/v1/runtime/ffmpeg/retry`
> resets that budget under the installation lock and attempts verified runtime resolution and
> executable version checks. It returns `200 {"available": true}` when both tools start, or `503 MEDIA_TOOLS_UNAVAILABLE`
> when the retry cannot complete. The request requires the normal bearer token and an open library.
> System-tool opt-in remains deferred; the endpoint does not enable arbitrary tool paths.

> **Addition 2026-12-23:** The message of `MEDIA_TOOLS_UNAVAILABLE` names two causes, the unsupported
> `FACEIDENTIFY_FFMPEG_DIR` setting and an installation in progress. Any other failure, an exhausted
> repair budget included, gets the general advice (connection or security software, then retry). A download stopped because the app closed does not use up an automatic attempt.

Primary resources:

```text
sources
artifacts
processing-runs
observations
occurrences
identities
people
evidence
search
jobs
cameras
runtime
settings
system
media
```

The REST API describes application capabilities rather than mirroring the ERD.

> **Decision 2026-11-11 (agent, delegated by the owner on 2026-11-09, D1; M7 step 1, plan C1 to C10 and section 5; reversible):** the `cameras` family, under `/api/v1`, with the existing error shape, cursor pagination and library gating. A camera is a capture device on this computer, opened through the pinned `ffmpeg` (DirectShow); network cameras are not supported (offline operation, #174). `GET /cameras/devices` lists the devices the computer offers now. `POST /cameras` configures one (a `CAMERA` Source with its device, `201`); `GET /cameras` and `GET /cameras/{id}` read configured cameras; `DELETE /cameras/{id}` removes the configuration only (its history stays unless deleted on purpose). `POST /cameras/{id}/start` begins a session (a `PROCESS_CAMERA_SESSION` job, `202`; one session runs at a time) and `POST /cameras/{id}/stop` ends it; `GET /cameras/{id}/status` reports the session; `GET /cameras/{id}/preview` returns the newest annotated frame from memory (never stored); `POST /cameras/{id}/search` captures one frame and answers as face search does (section 12.2), storing nothing. Camera history is read through the occurrence and unplaced-face reads filtered by the camera's Source and a UTC time range. The step that builds each route records its request and response shapes and its deletion routes beside this note. [Plan](../plans/M7_PLAN.md), [entry](../implementations/2026-11-11-m7-step1-camera-source-schema.md).
>
> **Addition 2026-12-23 (the owner asked for the fix; reversible):** a session's status has `dark`: true while it runs and has given only black pictures for about two seconds (a closed privacy shutter, usually). The preview is the newest picture read, with the last detected faces outlined; it does not wait for detection. [Entry](../implementations/2026-12-23-camera-preview-and-visits.md).

Internal concepts such as the following do not automatically receive CRUD endpoints:

- IdentityAssociation
- RecognitionResult
- ExecutionSegment
- IndexOperation
- RuntimeVariant
- ModelExport

---

# 5. Source API

## 5.1 Import

> **Decision 2026-12-09:** Video imports use the compatible system pair or verified bundled/local package, superseding the earlier pinned-only requirement. Existing format and failure protections remain.

```http
POST /api/v1/sources/import
```

Import creates application knowledge of a source.

Import does not automatically mean process. The API never starts processing by itself: the Library
screen asks for each picture as it arrives (a video waits for its own request).

The command supports the application's storage semantics:

```text
MANAGED
REFERENCED
```

For managed imports, application-owned bytes are copied into managed storage.

For referenced imports, the application stores a verified reference to an external user-owned file.

Referenced originals are never deleted by the application.

> **Decision 2026-10-02 (agent, M3 step 6; the spec leaves these open): how an image import behaves.** `ImportSourceUseCase` (`backend/app/sources/import_source.py`) reads the file once, into memory and up to a byte limit the caller sets, and decodes it (a JPEG, PNG, BMP or WebP, up to a pixel limit the caller sets) before anything is written, so a file that is not a usable image leaves no trace and what is validated is what is stored. A managed import then reserves a `PENDING` artifact, writes the bytes to its key, and in ONE transaction makes the artifact `AVAILABLE` and adds the Source; a crash leaves only what startup recovery already settles (a reservation without a file becomes `MISSING`, a written file without a Source becomes an `AVAILABLE` artifact nothing refers to; never a half-made Source). A referenced import checks the file's size first (inspecting hashes the whole file), then hashes and reads it and refuses it if the bytes read are not the bytes hashed. The Source records the size as shown (the orientation applied), has no thumbnail yet, and no Job or run is created: import is not processing. Importing the same file twice makes two Sources (no deduplication: a Source is the user's own entry). The blank-name check comes before the file is looked at.

> **Decision 2027-01-01 (owner: photo export with practical safety; the contract is the agent's):** `POST /sources/{id}/export` with `{"folder"}` (an absolute path, else `422 VALIDATION_ERROR`, to an existing folder outside the library and the app's own storage, else `400 EXPORT_FOLDER_INVALID`) copies the original's exact bytes there and answers `{file_name, already_there}`. The name is the imported file's, made acceptable to Windows; a taken name becomes `name (2).ext`, never a replacement, and a file that already holds these bytes under one of those names is the answer instead of a second copy. The bytes are checked against the recorded hash (`404 SOURCE_FILE_MISSING` when they are gone or differ). `409 EXPORT_FAILED`: the folder did not take the file, and nothing is left there. The library is not changed.

> **Decision 2027-01-01 (owner: folder import with practical safety; the contract is the agent's):** `skip_existing: true` on a managed import refuses a file whose exact bytes the library or its recycle bin already has (an `ACTIVE` or `RECYCLED` source with an `AVAILABLE` original) with `409 SOURCE_ALREADY_IMPORTED`, before anything is written. The desktop shell lists the files of a chosen folder and the window imports them one by one with it, so importing a folder again adds only what is new. It defaults to false: picking a file twice still makes two Sources. With `REFERENCED` it is a `422`.

> **Decision 2026-10-15 (owner; issue 188):** an image import also accepts an AVIF, through the same decoder and under the same byte and pixel limits as the other four formats, so the import formats are JPEG, PNG, BMP, WebP and AVIF. It is decoded by Pillow's built-in AVIF support (no new dependency). Authoritative source: `backend/infrastructure/media/image.py` and `docs/implementations/2026-10-15-avif-images.md`.

> **Decision 2027-01-02 (agent; awaiting the owner's approval, which merging the change gives; reversible):** an image import also accepts a HEIC or HEIF photograph (brand `heic`, `heix`, `heim`, `heis`, `hevc`, `hevx`, `hevm` or `hevs`, whatever its name), under the same byte and pixel limits (the pixels are counted from the file's own size property before anything is decoded), so the import formats are JPEG, PNG, BMP, WebP, AVIF and HEIC. It is decoded by the pinned FFmpeg (no new dependency; `pillow-heif` ships GPL code), the rotation and mirroring properties applied once and the EXIF orientation not; the Source records `image/heic` and the size as it is shown. A damaged one is `422 MEDIA_CORRUPT`; one whose FFmpeg cannot start is `503 MEDIA_TOOLS_UNAVAILABLE`. `GET /sources/{id}/media` answers a HEIC as a full-size upright JPEG (made for the request, never stored, its `ETag` ending `-jpeg`), because the window cannot show HEIC; an export still copies the original bytes. Authoritative source: `backend/infrastructure/media/heic.py` and `docs/implementations/2027-01-02-heic-images.md`.

> **Decision 2026-11-10 (agent, delegated by the owner on 2026-11-09, D1; M6 step 3; the owner may reverse it):** a file whose name ends in `.mp4`, `.m4v`, `.mov`, `.mkv`, `.webm` or `.avi` is imported as a `VIDEO` Source, managed or referenced, by the same request. The pinned `ffprobe` reads it before anything is written: it must be an MP4 or QuickTime, Matroska or WebM, or AVI container with a video stream that has a size and a duration; otherwise `415 MEDIA_FORMAT_UNSUPPORTED` (not such a video) or `422 MEDIA_CORRUPT` (named as a video but unreadable), and nothing is left behind. A video is never read into memory: a managed import streams it into storage (the three-step protocol above), a referenced one hashes it in place. Its byte limit is separate from the image limit (`413 SOURCE_FILE_TOO_LARGE`). When the FFmpeg tools are not installed the import answers `503 MEDIA_TOOLS_UNAVAILABLE`. The Source records the size as shown (a rotation of 90 or 270 degrees swaps width and height), `media_duration_ms` and the average frame rate; Source detail exposes `duration_ms`. No thumbnail is made. Authoritative source: `backend/infrastructure/media/video.py`, `docs/implementations/2026-11-10-m6-step3-video-import.md`.

---

## 5.2 Source queries

```http
GET /api/v1/sources
GET /api/v1/sources/{source_id}
```

Related resources:

```http
GET /api/v1/sources/{source_id}/observations
GET /api/v1/sources/{source_id}/occurrences
GET /api/v1/sources/{source_id}/people
GET /api/v1/sources/{source_id}/identities
GET /api/v1/sources/{source_id}/processing-runs
```

---

## 5.3 Process

```http
POST /api/v1/sources/{source_id}/process
```

Processing is asynchronous.

The command:

1. validates the source
2. resolves processing configuration
3. creates an immutable ProcessingConfigurationSnapshot
4. creates a ProcessingRun
5. creates a PROCESS_SOURCE Job
6. commits them atomically
7. wakes the scheduler after commit

> **Decision 2026-10-04 (owner; issue 98):** M3 accepts no mutable default or arbitrary
> ``resolved_configuration`` object. Its caller supplies a strict, versioned
> `ProcessingRequestV1`; the backend validates every selected catalog object and its compatibility
> in the request transaction, resolves it to the canonical immutable snapshot, then creates the
> run and Job. M4 may later turn mutable user/application defaults into this same request, but
> defaults never become a second processing-configuration model.

Response:

```http
202 Accepted
```

The response contains trackable Job and ProcessingRun resources.

---

## 5.4 Reprocess

```http
POST /api/v1/sources/{source_id}/reprocess
```

Reprocessing creates:

- a new ProcessingRun
- a new configuration snapshot
- a new Job

Historical processing provenance is preserved.

> **Decision 2026-11-09 (owner, D1; M6 step 1, issue 180; proposed 2026-10-22, approved with all eleven recommendations of PR 229):** the route's semantics, on image Sources.

Request: a `ProcessingRequestV1`, exactly as for `process` (5.3). Preconditions, checked in one transaction: the Source is visible (`404 SOURCE_NOT_FOUND` otherwise), `ACTIVE` with an `AVAILABLE` original, and has a current completed run (otherwise `409 SOURCE_STATE_CONFLICT`; a never-processed Source is processed, not reprocessed); no run of the Source is in flight (`409 SOURCE_BUSY`, which also makes a retried request safe). Response `202 Accepted`, the Job and the new ProcessingRun (its `supersedes_run_id` names the generation it will replace), `source.updated` is not emitted until activation.

Until activation the previous result stays current: Source detail, search, people views and counts show it, and the new run's output is invisible. On success one transaction makes the new run current and moves the previous run's observations, representations and occurrences to `SUPERSEDED`; the Source then emits `source.updated`. On failure or cancellation nothing changes for the user except the run's own state. Human decisions are carried over only through a trustworthy face correspondence; everything else is left for review (identity-and-memory-model 60.1). Persistence: PERSISTENCE_IMPLEMENTATION 12.1.

`POST /api/v1/sources/{source_id}/process` on a Source that already has a current run answers `409 SOURCE_ALREADY_PROCESSED`.

---

## 5.5 Recycle

```http
DELETE /api/v1/sources/{source_id}
```

This performs logical recycling.

It does not normally move physical media.

A successful request may return:

```http
204 No Content
```

> **Decision 2026-10-09 (owner confirmed the agent design of 2026-10-08; built):** a repeat on an already
> recycled Source is harmless (`204`, no event); a Source with processing in flight (a run `PENDING`,
> `RUNNING`, `PAUSING`, `PAUSED`, `CANCELLING` or `FINALIZING`) is refused with `409 SOURCE_BUSY`
> because acceptance needs an `ACTIVE` Source and the run would fail at its end; a Source whose
> original is being or has been deleted, or that is in no state that can be recycled, is refused with
> `409 SOURCE_STATE_CONFLICT`. (Clarified 2026-10-09: a Source whose deletion is pending or done is hidden,
> so recycle and restore answer `404 SOURCE_NOT_FOUND` for it; `409 SOURCE_STATE_CONFLICT` remains for a
> visible Source whose original is unavailable.) A change is announced as `source.updated`. Occurrences of a recycled
> Source stay in identity views, counts and (later) search, each carrying `source_recycled: true`.

---

## 5.6 Restore

```http
POST /api/v1/sources/{source_id}/restore
```

Restores a logically recycled Source where possible. It answers `200` with the Source, a repeat on an
`ACTIVE` Source is harmless, and a Source that cannot be restored (its original is being or has been
deleted) is `409 SOURCE_STATE_CONFLICT`. Restoring never reprocesses: the faces, identities and history
were never touched.

---

## 5.7 Permanent deletion

```http
POST /api/v1/sources/{source_id}/permanent-delete
```

Permanent deletion removes application-owned managed artifacts according to retention and reference rules.

For REFERENCED media, the external original is never physically deleted.

> **Decision 2026-10-09 (owner confirmed the agent design; built; the safeguards below are the owner's):** only a Source
> in the Recycle Bin can be deleted (`409 SOURCE_NOT_RECYCLED` otherwise, `409 SOURCE_BUSY` while a run is in flight). The
> answer is `204` when only the tombstone remains and `202` with `{state: DELETING, outstanding: [...]}`
> when part could not finish (retried at the next start); a repeat is harmless and announces nothing, a
> change is announced as `source.updated`. Afterwards `GET /sources/{id}` is `404`. Evidence and named
> people stay; the Source row stays as a `DELETED` tombstone so retained Evidence still resolves it.
> Retained records keep decision types, ids, timestamps and similarity scores, and lose every reference
> to deleted representations, crops, runs and other biometric artifacts; the tombstone holds no
> recoverable file name, path or sensitive metadata (revision `0010` clears a referenced original's
> path). `202` means the deletion is durably scheduled or partly done and the rest is guaranteed to
> resume after a restart; it is never presented as fully deleted. While it is pending the Source is
> already unreachable through every library, search, occurrence, run and media route (`404`), a retry
> is idempotent, and what is owed stays visible (the `202` body and `/readiness`).

---

# 6. Processing Runs

```http
GET  /api/v1/processing-runs
GET  /api/v1/processing-runs/{run_id}
GET  /api/v1/processing-runs/{run_id}/segments
GET  /api/v1/processing-runs/{run_id}/progress

POST /api/v1/processing-runs/{run_id}/pause
POST /api/v1/processing-runs/{run_id}/resume
POST /api/v1/processing-runs/{run_id}/cancel
POST /api/v1/processing-runs/{run_id}/retry
```

```http
GET  /api/v1/processing/batch?since=<time>
POST /api/v1/processing/batch/stop
POST /api/v1/processing/batch/start
```

The batch routes work on every visible picture whose original is there (not a video, a camera, a
recycled, deleted or missing source), however many pages the library list has. `GET` counts them by
their newest run: `done`, `active` (queued or being processed), `failed`, `waiting` (never
processed, or stopped). `as_of` is the server's time of the reading. With `since`, `batch` also
counts the pictures whose newest run was requested after that time (`total`, `done`, `failed`,
`active`; a stopped or recycled picture is not in it): a screen that last saw nothing queued keeps
that `as_of` and asks with it, so the batch is what was added since, however much the library held. `stop` cancels the picture runs still queued; one already started ends by
itself. `start` ("Process all") queues the pictures that are waiting or failed. A repeat of either
changes nothing more, and a picture with a run in flight is never queued twice (`SOURCE_BUSY`).

A ProcessingRun represents logical processing history and provenance.

A Job represents schedulable/executable work.

They are related but not equivalent.

---

# 7. People API

A Person represents semantic human identity.

```http
POST  /api/v1/people
GET   /api/v1/people
GET   /api/v1/people/{person_id}
PATCH /api/v1/people/{person_id}
DELETE /api/v1/people/{person_id}
```

Related resources:

```http
GET /api/v1/people/{person_id}/identities
GET /api/v1/people/{person_id}/occurrences
GET /api/v1/people/{person_id}/sources
GET /api/v1/people/{person_id}/evidence
```

Identity assignment:

```http
POST /api/v1/people/{person_id}/assign-identity
POST /api/v1/people/{person_id}/remove-identity
```

These operations represent semantic human corrections.

They must not be implemented as raw foreign-key edits without correction/evidence history.

One Person may own multiple visual Identities.

An unknown Identity does not require a fake Person.

---

# 8. Identity API

An Identity represents persistent visual identity.

```http
GET /api/v1/identities
GET /api/v1/identities/{identity_id}
```

Related resources:

```http
GET /api/v1/identities/{identity_id}/observations
GET /api/v1/identities/{identity_id}/occurrences
GET /api/v1/identities/{identity_id}/evidence
GET /api/v1/identities/{identity_id}/sources
```

---

## 5.8 Face model installation (runtime)

The face models are never bundled and never downloaded by the application (M8 decision R6): the
user obtains them and points the application at them.

> **Decision 2026-12-10 (owner):** Setup also offers an explicit download of the supported
> InsightFace `buffalo_l` release from its official HTTPS source. The user sees its research-only
> terms and confirms before any request. The downloaded archive and the two model files are checked
> against pinned size and SHA-256 values before installation; failure leaves the existing package
> intact. Local folder or zip import remains available without a network connection. Normal use
> stays offline. This supersedes the no-download portion of R6; it does not grant model rights or
> make arbitrary model files compatible with an existing representation space.

`POST /api/v1/runtime/models/download` takes `{accept_research_terms: true}` and starts a
bounded download of the pinned archive from the official HTTPS release. A missing or false
confirmation is rejected before network access. The response is the same model state as an import;
download, integrity and installation failures use a non-sensitive error and do not replace an
existing package. Redirects must remain HTTPS. No photographs, embeddings or library contents
are sent in the request. A separate open model import is not implied by this contract.

> **Decision 2026-12-12 (owner):** `GET /api/v1/runtime/models/download/progress` reports
> transient, authenticated download status: `phase` is `idle`, `downloading`,
> `verifying_installing`, `completed` or `failed`; `received_bytes` counts archive bytes received,
> and `total_bytes` is the pinned archive size. Verification and installation are indeterminate.
> Status resets on backend restart; it contains no paths or raw error details. The existing POST,
> consent, security limits and installation contract remain unchanged. A retry starts a new status.

```http
GET  /api/v1/runtime/models
POST /api/v1/runtime/models/install
```

`GET` answers `{package_key, installed, licence, source_url, files: [{name, size_bytes, sha256}]}`:
what the application needs, the licence it comes under (research use only for the reference
`buffalo_l` models) and the exact size and SHA-256 each file must have. `POST` takes
`{path}` (absolute: a folder holding the files, or the downloaded zip), checks every file against
that table and installs the package with a DirectML, a CUDA and a CPU variant per model, so a
machine with a working GPU uses it and every other machine runs on the CPU. It answers `201` with
the same state.

Errors: `400 MODEL_SOURCE_INVALID` (the path does not exist, a file is missing, or a file is not
the selected model; the message names the file, never a path), `409 MODELS_ALREADY_INSTALLED`
(different models are installed under the same key). Installing the same models again answers
`201` and changes nothing, except that a package installed before it had DirectML variants gains
them in place (the same models, more variants: persistence 18, delegated decision 2026-11-13). Only the development profile accepts a folder that declares itself a
fixture (`fixture.json`), so tests can run the flow without the weights; a production build
refuses it like any other file that is not in the table.

---

## 5.9 Recognition mode (runtime)

How automatic recognition is the user's choice (M8 decision R7). The package ships no policy and
never overwrites one; without a policy processing is unavailable and says so.

```http
GET /api/v1/runtime/recognition-mode
PUT /api/v1/runtime/recognition-mode
```

`GET` answers `{mode, options: [{mode, description, policy}]}`: `mode` is `NONE` (no policy yet),
`ASSISTED`, `AUTOMATIC` or `CUSTOM` (a policy file this application did not write, which is left as
it is), and each option carries the exact policy it would write. *Assisted* is the abstain-only
policy: every face after the first waits for the user. *Automatic* is the owner-approved point
(match threshold 0.45, margin 0.10, no automatic new identity). `PUT` takes `{mode, shown_version}`
(the version the user was shown for that mode) and writes that policy atomically; the real profile
reads it on every request, so it applies at once. Errors: `409 POLICY_NOT_CONFIRMED` (a version
other than the one shown), `409 POLICY_NOT_REPLACEABLE` (a custom policy is installed).


---

## 5.10 Approved network locations (settings)

> **Decision 2026-11-14 (agent, under the owner's locked decision of 2026-10-14 on issue 174 and his brief of 2026-11-14):**
> this is *user-authorized LAN access*, a deliberate act, and not the application's default offline
> operation. By default nothing on a network is read. Face search by path may read a picture on a share
> only if the user approved that share, or a folder on it, by name here. The application never asks for,
> stores or forwards a network credential: a read uses the signed-in user's own Windows permissions. The
> backend stays bound to the trusted local desktop context (loopback, launch token, origin checks).

```http
GET    /api/v1/settings/network-roots
POST   /api/v1/settings/network-roots
DELETE /api/v1/settings/network-roots/{id}
```

`GET` answers `{roots: [{id, path, approved_at}]}`. `POST` takes `{path}`, a share (`\\server\share`) or a
folder on one, and answers `201` with the root; approving a root already approved answers `201` with the
existing entry. The text is compared, never resolved: **approving does not contact the host**, so an
unreachable or unknown name is accepted. A root covers itself and what lies below it, compared without regard
to ASCII case or separator style, component by component (`share2` is not inside `share`; a non-ASCII
name is compared exactly). `DELETE` revokes it
(`204`). The list is machine-local state, not part of the library.

Errors: `400 NETWORK_ROOT_INVALID` (not a share or a folder on a share: a drive path, a device namespace such
as `\\.\` or `\\?\GLOBALROOT`, a missing share, a WebDAV host or its `DavWWWRoot` share name, an administrative
or hidden share whose name ends in `$` (`C$`, `IPC$`), a wildcard, a stream, a reserved device name or `..`; the
message never repeats the text), `404 NETWORK_ROOT_NOT_FOUND`, `422` (a path longer than 1024 characters),
`503 NETWORK_ROOTS_UNREADABLE` (the file is there but cannot be read or trusted: nothing is approved and nothing
is written over it).

---

## 8.1 Merge

```http
POST /api/v1/identities/merge
```

Conceptual request:

```json
{
  "identity_ids": ["...", "..."],
  "preferred_identity_id": "..."
}
```

Merge is a domain operation, not CRUD.

It may affect:

- identity associations
- Person relationships
- Evidence
- Occurrences
- memory state
- representation eligibility
- IndexOperations
- correction history

---

## 8.2 Split

```http
POST /api/v1/identities/{identity_id}/split
```

A split identifies selected observations/evidence that should form a new Identity.

The backend reconstructs the resulting memory and index state.

---

## 8.3 Forget

```http
POST /api/v1/identities/{identity_id}/forget
```

Forgetting is a semantic memory operation.

It is not equivalent to generic DELETE.

It may:

- retire biometric representations
- remove index eligibility
- create REMOVE IndexOperations
- remove or retain evidence according to policy
- schedule eligible managed artifacts for deletion
- preserve necessary correction/deletion history

> **Agent design 2026-10-09 (awaiting the owner's confirmation; built):** the body carries the
> `expected_revision` the caller saw (a changed identity is `409 IDENTITY_CHANGED`; an unknown or
> not-active one is `404 IDENTITY_NOT_FOUND`). The answer is `204` when every vector is erased and `202`
> with `{outstanding: [...]}` when part of the cleanup is still owed (the identity is already forgotten
> and unrecognizable; recovery is marked degraded in `/readiness`); a repeat is harmless and announces
> nothing. `POST /api/v1/people/{person_id}/forget` runs it on each identity of a Person and keeps the
> Person and their name; it answers the same way (`404 PERSON_NOT_FOUND`). A forgotten identity's
> occurrences stop being authoritative, and `IDENTITY_FORGOTTEN` Evidence keeps ids only.

---

# 9. Observations

Observations are system-generated.

Normal API access is primarily read-only:

```http
GET /api/v1/observations
GET /api/v1/observations/{observation_id}
```

The normal frontend does not POST arbitrary observations.

A conceptual observation response includes:

```text
id
source_id
normalized bounding box
face crop media reference
identity if known
person if known
timestamp/frame metadata where applicable
created_at
```

Bounding boxes use normalized coordinates.

> **Addition 2026-12-31:** `GET /api/v1/sources/{source_id}/faces/{observation_id}/crop` answers a
> video face as a JPEG cut from the frame it was seen in, decoded for the request and never stored
> (`Cache-Control: no-store`). `404 MEDIA_NOT_FOUND` when the face is not current or the video is not
> there, `422 MEDIA_CORRUPT`, `503 MEDIA_TOOLS_UNAVAILABLE`. `face_crop` holds this address for a video
> face and the kept crop's for a camera face; an occurrence's `source_type` tells them apart. Details:
> `docs/implementations/2026-12-31-video-face-pictures.md`.

> **Addition 2027-01-01:** the same address answers a face in an image, so `face_crop` is always
> present. A face's picture is at most 192 pixels on its longer side.
> `GET /api/v1/sources/{source_id}/preview` answers an image as a JPEG of at most 640 pixels on its
> longer side, upright, made for the request and never stored (`Cache-Control: no-store`):
> `404 SOURCE_FILE_MISSING`, `404 MEDIA_NOT_FOUND` for a video, `422 MEDIA_CORRUPT`. Four photographs
> are decoded at once; further requests wait.

---

# 10. Occurrences

```http
GET /api/v1/occurrences
GET /api/v1/occurrences/{occurrence_id}
```

Filters may include:

```text
person_id
identity_id
source_id
```

For video/camera sources, occurrences may later include:

```text
start_ms
end_ms
representative preview
```

---

# 11. Evidence

```http
GET /api/v1/evidence
GET /api/v1/evidence/{evidence_id}
```

Evidence may include types such as:

```text
RECOGNITION
RECOGNITION_ABSTAINED
HUMAN_CORRECTION
```

Recognition evidence distinguishes:

```text
raw similarity
calibrated confidence
decision
```

> **Decision 2026-10-05 (owner; issue 104):** `RECOGNITION_ABSTAINED` records the immutable historical reason that a recognition event did not assign an Identity. A later resolution appends separate evidence rather than editing this record.

These concepts must never be conflated.

Full evidence details may expose model/runtime/calibration provenance for advanced inspection.

Normal UI responses should avoid unnecessary raw ML diagnostics.

---

# 12. Search

## 12.1 General search

```http
GET /api/v1/search?q=alice
```

Search may return heterogeneous results such as:

- Person
- Identity
- Source
- Occurrence
- visual match

> **Decision 2026-10-09 (owner confirmed the defaults below; built, 5a):** `q` is one text (1 to 200
> characters), matched case-insensitively as a whole against Person names, unnamed Identity labels
> (`Person A1B2C3`), Source file names and, through them, Occurrences. `recycled` is `exclude` (the
> default), `include` (recycled images are marked `source_recycled`) or `only`; `types` narrows the result
> kinds; `limit` is 1 to 50. Results are grouped by kind and ranked inside each (exact, prefix, contains),
> never fused; the response carries `coverage` (images looked through and not yet processed) and `ranking`
> (`NAME_LOOKUP`, `rule-v1`). A Person with nothing left to see is found with `visual_support: false`; one whose biometric memory was forgotten
> carries `biometric_memory_forgotten: true` and stays findable by name.
> Sources being or already deleted never appear. Face search is section 12.2.

---

## 12.2 Face search

> **Decision 2026-12-10 (owner):** Picture and camera face searches may opt in with `include_crops=true` to receive temporary JPEG crops from the same oriented pixels used for detection. Default responses omit crops. Each face-indexed entry is `available`, `unavailable`, or `limit`; only the first 32 faces are eligible and `limit` applies to later entries. Available base64 strings are at most 32 KiB each, and their JPEG pixels are never upscaled and are at most 256 pixels on the longest side. Square framing matches the existing tile; clipped edge crops include normalized placement within the square. Crop generation failure does not fail recognition. Crop-bearing responses use `Cache-Control: no-store`; no image is persisted or returned through the MCP bridge. Any client holding the existing backend bearer capability can request crops; the owner accepted that local access boundary. Recognition policy is unchanged.

```http
POST /api/v1/search/face
```

Face search is logically a query even though POST is used for binary/body input.

Flow:

```text
temporary input
→ decode
→ detect
→ represent
→ ANN candidate retrieval
→ authoritative SQLite revalidation
→ recognition/calibration
→ ranking
→ response
→ temporary cleanup
```

By default it creates no:

- Source
- Observation
- Identity
- Evidence
- persistent memory

Persistence requires an explicit later command such as import/save/use-as-evidence.

Repeating the same face search must not grow memory.

> **Decision 2026-10-10 (owner chose the input and presentation; built, 5b):** the body is either the image
> bytes (any image content type) or JSON `{"path": "<a file on this computer>"}`; the same size and pixel
> limits as import apply; only JPEG, PNG, BMP and WebP are accepted (PDF is not). The answer has one entry per
> detected face (`bounding_box`, `detection_score`, `status` of `IDENTITY_ANSWER`, `POSSIBLE_PEOPLE` or
> `UNKNOWN`, the policy `reason`, `possible_people` with `similarity` and `matching_faces`, and
> `retrieval_complete`); `ranking.similarity` is `COSINE_UNCALIBRATED`. A picture with no face is `200` with
> `faces: []`. Errors: `400 QUERY_IMAGE_UNREADABLE`, `413`, `415`, `422`, `503 PROCESSING_UNAVAILABLE`,
> `503 PERCEPTION_UNAVAILABLE`, `503 SEARCH_INDEX_UNAVAILABLE`, `429 FACE_SEARCH_BUSY` (at most three in flight). A path may name any readable local file (the
> bearer token already grants import of any file) except a network path; the body is size-checked as it
> arrives and the answer is built in the same read transaction that validated the candidates.

> **Decision 2027-01-02 (owner chose when; the contract is the agent's):** `POST /search/face/warm` starts the worker, loads both models and opens the index, so that the first search does not wait for them. The window sends it when Search is opened, not when the app is; it does its work once for as long as the app is open. It answers `204` once ready, and also when something cannot be started: the search itself says what is wrong. It reads no picture and keeps nothing.

> **Decision 2026-12-15:** The owner confirmed that the approved-share policy in section 5.10
> supersedes the network-path exclusion above. Default deny remains, and approved network reads
> must have bounded, isolated acquisition and I/O before they are enabled, as required by the
> owner's locked decision on issue 174. This is the intended contract; approved-share reads are
> not yet implemented on main.

> **Decision 2026-10-15 (owner; issue 188):** face search also accepts an AVIF, under the same size and
> pixel limits as import, so the accepted query formats are JPEG, PNG, BMP, WebP and AVIF (PDF still is not).
> Decoded by Pillow's built-in AVIF support (no new dependency); see the import note of the same date.

> **Decision 2027-01-02 (agent; awaiting the owner's approval, which merging the change gives):** face search also accepts a HEIC, under the same limits, so the accepted query formats are JPEG, PNG, BMP, WebP, AVIF and HEIC (PDF still is not). See the import note of the same date.

---

# 13. Jobs

Initial Job types:

```text
PROCESS_SOURCE
REPROCESS_SOURCE
REBUILD_INDEX
RETRAIN_MODEL
INSTALL_RUNTIME
CLEAN_STORAGE
```

Job API:

```http
GET /api/v1/jobs
GET /api/v1/jobs/{job_id}

POST /api/v1/jobs/{job_id}/pause
POST /api/v1/jobs/{job_id}/resume
POST /api/v1/jobs/{job_id}/cancel
POST /api/v1/jobs/{job_id}/retry
```

---

> **Decision 2026-11-10 (agent, delegated by the owner, D1; M6 step 7, D10; reversible):** pause and resume are for video runs: `pause` asks a `RUNNING` video job to stop at the end of its chunk (job and run `PAUSING`, then `PAUSED` with the chunk's checkpoint written); `resume` moves a `PAUSED` job to `QUEUED` and its run to `PENDING`, and the run continues after its last chunk under a new execution segment (a pause that a crash settled before the first chunk resumes from the start: nothing was committed); a `PAUSED` run can be cancelled, and a `PAUSING` one asked to cancel stops at its next batch instead (`CANCELLING`); a command addressed to a job acts only if it is the run's current attempt; a repeat changes nothing; anything else answers `409 JOB_INVALID_TRANSITION`. A retry of a video run that stopped `INTERRUPTED` or `FAILED` with a chunk checkpoint, whose frozen snapshot can still be planned, is a new Job on the SAME run (`PENDING` again); otherwise a retry is a new run. A run therefore has one job, or more after such a retry; its newest attempt is its job. One heavy movie at a time: one scheduler loop claims video jobs and never while a video run is `RUNNING`, `PAUSING`, `CANCELLING` or `FINALIZING`; another loop claims everything else, both sharing the one worker. A video job's progress counts sampled slots of the whole video. [Entry](../implementations/2026-11-10-m6-step7-movie-workflow.md).

---

# 14. Job State Machine

States:

```text
QUEUED
RUNNING
PAUSING
PAUSED
CANCELLING
CANCELLED
COMPLETED
FAILED
INTERRUPTED
```

Normal lifecycle:

```text
QUEUED
  ↓
RUNNING
 ├──────────────→ COMPLETED
 ├──────────────→ FAILED
 │
 ├→ PAUSING → PAUSED → QUEUED
 │
 └→ CANCELLING → CANCELLED
```

Unexpected loss of active execution may result in:

```text
INTERRUPTED
```

Active/transitional work discovered after process crash is not silently treated as still running.

---

# 15. Resume vs Retry

Resume continues a paused Job.

```text
PAUSED
→ QUEUED
→ RUNNING
```

Retry creates a new Job attempt linked to the previous Job.

Conceptually:

```text
Job B.retry_of_job_id = Job A.id
```

Terminal Job history is not rewritten.

For resumable processing, a retry may continue the same logical ProcessingRun from a valid checkpoint with a new ExecutionSegment.

Explicit source reprocessing creates a new ProcessingRun.

---

# 16. Job Priority

Priorities:

```text
INTERACTIVE
HIGH
NORMAL
LOW
MAINTENANCE
```

Scheduling is cooperative.

V1 supports one heavy movie-processing pipeline at a time.

The scheduler must not evolve into a general distributed resource scheduler without measured need.

---

# 17. Progress Contract

Progress supports:

```text
DETERMINATE
INDETERMINATE
```

Determinate:

```json
{
  "mode": "DETERMINATE",
  "completed": 43,
  "total": 100,
  "fraction": 0.43
}
```

Indeterminate:

```json
{
  "mode": "INDETERMINATE",
  "message": "Analyzing media"
}
```

No fake percentages.

`fraction` is derived from `completed / total`.

Progress is informational.

A checkpoint is durable recovery state.

They are not the same concept.

---

# 18. Checkpoints

A checkpoint means:

> All work before this point is durably settled enough that execution can safely resume from here.

Checkpoint payloads are job-specific and versioned.

For processing they may include:

```text
processing_run_id
source position
completed chunk/segment
durable output watermark
created_at
```

Pause reaches a safe checkpoint before transitioning to PAUSED.

Checkpoint advancement must never move ahead of durable output.

---

# 19. API Response Conventions

Use:

```text
200 OK
→ synchronous success with body

201 Created
→ resource created synchronously

202 Accepted
→ durable asynchronous operation accepted

204 No Content
→ successful operation with no useful response body
```

Async responses must provide trackable resources.

Do not return only:

```json
{
  "message": "Started"
}
```

A processing command should return Job and ProcessingRun identifiers.

---

# 20. API Schema Conventions

API schemas represent application concepts, not database rows.

Use explicit Pydantic request and response schemas.

Do not directly serialize SQLAlchemy models as the public API contract.

IDs are UUIDs internally and opaque strings to the frontend.

Timestamps are timezone-aware ISO-8601 UTC values.

Enums use stable uppercase machine values.

Example:

```text
AVAILABLE
MISSING
RUNNING
COMPLETED
```

---

# 21. Summary vs Detail

Collection endpoints return compact summaries.

Detail endpoints return richer resources.

Example Source summary:

```text
id
type
display_name
availability
processing_status
thumbnail
created_at
updated_at
```

Source detail may additionally include:

```text
storage_mode
media metadata
artifact information
latest_processing_run
counts
deletion state
```

Physical filesystem paths are not normally exposed.

---

# 22. Media References

API resources refer to media through an abstract MediaReference.

Conceptually:

```json
{
  "id": "...",
  "kind": "FACE_CROP",
  "url": "/api/v1/media/...",
  "content_type": "image/jpeg"
}
```

Optional dimensions may be included.

No filesystem path is exposed to ordinary frontend code.

---

# 23. Error Contract

All REST errors use one shape:

```json
{
  "error": {
    "code": "SOURCE_NOT_FOUND",
    "message": "The requested source could not be found.",
    "details": null,
    "retryable": false,
    "diagnostic_id": "..."
  }
}
```

Fields:

```text
code
→ stable semantic machine code

message
→ safe human-readable description

details
→ structured contextual data where useful

retryable
→ whether repeating the operation may succeed

diagnostic_id
→ optional correlation identifier for logs
```

---

# 24. Error Codes

Representative codes:

```text
SOURCE_NOT_FOUND
SOURCE_UNAVAILABLE
SOURCE_ALREADY_PROCESSING

PERSON_NOT_FOUND

IDENTITY_NOT_FOUND
IDENTITY_MERGE_CONFLICT
IDENTITY_SPLIT_INVALID

JOB_NOT_FOUND
JOB_INVALID_TRANSITION

MEDIA_NOT_FOUND
MEDIA_UNAVAILABLE
MEDIA_CORRUPT
MEDIA_FORMAT_UNSUPPORTED
SOURCE_FILE_MISSING
SOURCE_RELOCATION_REQUIRED

RUNTIME_UNAVAILABLE
RUNTIME_PACKAGE_INVALID

ML_WORKER_UNAVAILABLE
ML_INFERENCE_FAILED

INDEX_UNAVAILABLE
SEARCH_INDEX_REBUILDING

VALIDATION_ERROR
INVALID_CURSOR
CONFLICT
INTERNAL_ERROR
```

> **Decision 2026-11-10 (agent, delegated, D1; M6 step 3):** `MEDIA_TOOLS_UNAVAILABLE` (`503`): a video was given but the pinned FFmpeg tools are not installed (section 5.1).

> **Decision 2026-11-11 (agent, delegated by the owner on 2026-11-09, D1; M7 step 1; reversible):** camera errors: `CAMERA_NOT_FOUND` (`404`), `CAMERA_BUSY` (`409`: a session is already running), `CAMERA_IN_USE` (`409`: another program holds the device), `CAMERA_ACCESS_DENIED` (`403`: Windows refuses camera access to desktop apps) and `CAMERA_DISCONNECTED` (`503`: the device is not present). [Entry](../implementations/2026-11-11-m7-step1-camera-source-schema.md). Added 2026-12-24: `CAMERA_CANNOT_OPEN` (`503`: Windows lists the device but it does not open). [Entry](../implementations/2026-12-24-remembered-cameras.md).

Expected application errors are deliberately mapped.

Unexpected errors return `INTERNAL_ERROR` and a diagnostic ID without exposing tracebacks.

---

# 25. HTTP Error Semantics

Use conventional status codes:

```text
400
→ malformed semantic request

404
→ resource not found

409
→ current state conflicts with requested transition

413
→ payload too large

415
→ unsupported media type

422
→ validation failure

500
→ unexpected internal failure

503
→ required capability temporarily unavailable
```

FastAPI/Pydantic validation errors are normalized into the same application error shape.

---

# 26. Pagination

Growing collections use cursor/keyset pagination.

Response:

```json
{
  "items": [],
  "page": {
    "next_cursor": "...",
    "has_more": true
  }
}
```

Default:

```text
limit = 50
```

Maximum:

```text
limit = 200
```

The cursor is opaque.

It may encode:

- sort value
- unique ID tie-breaker
- query/sort context
- cursor version

Cursor pagination is forward-only in V1.

---

# 27. Pagination Rules

Ordering must be deterministic.

Every ordering includes a unique tie-breaker.

Queries normally fetch:

```text
limit + 1
```

to determine `has_more`.

`total_count` is not required.

A cursor is valid only for the query/filter/sort context for which it was created.

Invalid cursors return:

```text
400 INVALID_CURSOR
```

---

# 28. Face Search Pagination

ANN face search does not use cursor pagination initially.

It uses bounded:

```text
top_k
limit
```

because the uploaded query face is ephemeral and ANN ranking is fundamentally different from ordinary relational list pagination.

---

# 29. Media Delivery

Metadata travels as JSON.

Media bytes use dedicated endpoints.

```http
GET /api/v1/media/{media_id}
GET /api/v1/sources/{source_id}/media
```

Possible derived media kinds:

```text
THUMBNAIL
FACE_CROP
PREVIEW
VIDEO_FRAME
```

Do not embed ordinary media as base64 in JSON.

---

# 30. Media HTTP Behavior

Images should use appropriate:

```text
Content-Type
ETag
Cache-Control
```

Large media is streamed.

Video delivery should support HTTP Range requests when implemented.

A future frame endpoint may look like:

```http
GET /api/v1/sources/{source_id}/frame?timestamp_ms=...
```

No arbitrary filesystem-serving endpoint is allowed.

---

# 31. WebSocket

One primary event connection:

```text
WS /api/v1/events
```

REST remains authoritative.

WebSocket is used for:

- progress notification
- state-change notification
- runtime fallback notification
- index/runtime status changes
- future camera notifications

---

# 32. WebSocket Envelope

```json
{
  "version": 1,
  "event_id": "...",
  "sequence": 1842,
  "type": "processing_run.updated",
  "occurred_at": "2026-01-01T00:00:00Z",
  "resource": {
    "type": "processing_run",
    "id": "..."
  },
  "data": {}
}
```

Fields:

```text
version
event_id
sequence
type
occurred_at
resource
data
```

---

# 33. WebSocket Event Namespaces

Examples:

```text
job.*
processing_run.*
source.*
identity.*
person.*
runtime.*
worker.*
index.*
system.*
camera.*      future
```

Events are notifications.

> **Decision 2026-11-11 (agent, delegated by the owner on 2026-11-09, D1; M7 step 1; reversible):** the `camera.*` namespace holds `camera.session.updated` (a session started, reconnected or ended) and `camera.encounter.closed` (an encounter was persisted), best effort like every event. [Entry](../implementations/2026-11-11-m7-step1-camera-source-schema.md).

The frontend should normally invalidate/refetch authoritative REST data instead of reconstructing complex state exclusively from events.

---

# 34. WebSocket Reliability

Delivery is not treated as exactly-once.

Events may occasionally be:

```text
duplicated
missed
coalesced
```

`sequence` allows the frontend to detect gaps.

On reconnect or sequence uncertainty:

```text
refetch through REST
```

No durable WebSocket replay/event-sourcing system is required.

---

# 35. ML Worker Boundary

FastAPI communicates with one persistent ML worker process.

Control plane:

```text
multiprocessing.Connection
```

Large-data plane:

```text
multiprocessing.SharedMemory
```

The worker owns loaded inference sessions.

The worker has no direct SQLite dependency.

---

# 36. MLRequest

Base conceptual structure:

```text
MLRequest
├── version
├── request_id
├── operation
├── component
├── input
├── options
└── execution_context
```

`request_id` correlates request and response.

Execution context may include:

```text
job_id
processing_run_id
execution_segment_id
```

for diagnostics/provenance correlation.

---

# 37. ML Operations

Initial operations:

```text
DETECT_FACES
GENERATE_REPRESENTATIONS
```

Potential:

```text
ASSESS_FACE_QUALITY
```

only if the selected quality approach genuinely warrants a model-backed worker operation.

The worker does not expose application-domain operations such as:

```text
RECOGNIZE_PERSON
CREATE_IDENTITY
REMEMBER
MERGE_IDENTITIES
FIND_PERSON
```

---

# 38. Detection Contract

Detection input uses decoded image/frame data, normally through SharedMemory.

Recommended canonical representation:

```text
RGB
uint8
HWC
contiguous
orientation already applied
```

Exact preprocessing is finalized with the selected detector.

Output includes:

```text
input_index
detection_index
normalized bounding box
detection score
optional landmarks
```

Zero detected faces is a successful result, not an inference error.

---

# 39. Representation Contract

Representation generation receives:

```text
frame/image
face geometry
optional landmarks
```

The representation component owns model-specific:

```text
alignment
resize
normalization
tensor conversion
output normalization
```

Output includes:

```text
input_index
face_index
dimension
dtype
normalization information
embedding
```

The system must not assume a permanent fixed embedding dimension such as 512.

---

# 40. Representation Spaces

Every durable representation belongs to a semantic RepresentationSpace.

RepresentationSpace determines whether vectors may legitimately be compared.

It defines concepts such as:

```text
dimension
dtype
normalization
distance/similarity metric
semantic compatibility
```

Two models producing the same vector dimension are not automatically compatible.

Separate incompatible spaces use separate ANN indexes.

---

# 41. MLResponse

Every accepted MLRequest terminates as:

```text
SUCCESS
ERROR
```

unless the worker/process/IPC itself fails.

Conceptual structure:

```text
MLResponse
├── version
├── request_id
├── status
├── output
├── execution
├── timings
└── error
```

---

# 42. ML Execution Provenance

Every response reports actual execution information such as:

```text
component_version_id
runtime_variant_id
provider
device
```

The worker must not silently change from CUDA to CPU.

Runtime fallback is controlled by FastAPI.

---

# 43. ML Error Codes

Representative worker errors:

```text
INVALID_REQUEST
UNSUPPORTED_PROTOCOL_VERSION

COMPONENT_NOT_AVAILABLE
COMPONENT_LOAD_FAILED

RUNTIME_VARIANT_NOT_AVAILABLE
RUNTIME_INITIALIZATION_FAILED

INVALID_INPUT
INFERENCE_FAILED
OUT_OF_MEMORY

SHARED_MEMORY_UNAVAILABLE
SHARED_MEMORY_INVALID

INTERNAL_WORKER_ERROR
```

A worker crash may produce no MLResponse.

The supervisor handles that separately.

---

# 44. SharedMemory Descriptor

Large inputs/outputs are transferred using descriptors rather than copying through the control channel.

Conceptually:

```text
SharedMemoryDescriptor
├── name
├── size_bytes
├── dtype
├── shape
├── strides
├── layout
└── readonly
```

Descriptors are validated before access.

---

# 45. SharedMemory Ownership

Core rule:

> The creator owns lifetime.

For FastAPI-created input:

```text
FastAPI allocates
→ worker reads
→ terminal response
→ FastAPI closes/unlinks
```

For worker-created output:

```text
worker allocates
→ FastAPI reads/copies/persists
→ RELEASE_OUTPUT
→ worker unlinks
```

The receiver does not silently assume ownership.

> **Decision 2026-10-02 (agent, M3 step 5; found by a crash while testing): segments are accessed through scoped views, never through a retained array.** Closing a shared-memory segment while a NumPy array over it still exists raises nothing in Python or NumPy, and touching that array afterwards crashes the process (a segmentation fault). So `backend/infrastructure/resources/shared_memory.py` hands out no long-lived array: `OwnedSegment` and `AttachedSegment` expose `view()` (a context manager counting open views; a segment with one cannot be released or closed), `copy()` and, for the owner, `write()`. A view must not be kept past its `with` block, and that is not enforced (an array saved from a view still points at the memory after a release). A descriptor is also checked against the real segment's size on attach, only names with our prefix are opened, and `readonly` is advisory. On Windows a segment lives until its last handle closes (`unlink` does nothing), so a dead process frees what it held and the startup cleanup of section 46 has nothing to do; there is none, because this application is Windows-only.

---

# 46. SharedMemory Recovery

Each process tracks owned segments in memory.

On worker death:

```text
FastAPI cleans its input segments
```

On parent loss:

```text
worker cleans owned outputs and exits
```

On whole-application crash:

```text
startup performs best-effort stale application-owned SharedMemory cleanup
```

SharedMemory is never authoritative state.

---

# 47. ML Worker Lifecycle

Ownership:

```text
Tauri
  ↓
FastAPI
  ↓
MLSupervisor
  ↓
ML Worker
```

Worker lifecycle conceptually includes:

```text
STOPPED
STARTING
READY
BUSY
STOPPING
UNAVAILABLE
FAILED
```

`READY` means the worker process and IPC protocol are usable.

It does not require every model to be preloaded.

Components are loaded lazily.

---

# 48. Worker Handshake

Conceptually:

```text
Worker → HELLO
FastAPI → INITIALIZE
Worker → READY
```

HELLO includes:

```text
protocol_version
worker_instance_id
capabilities
```

The worker instance ID is ephemeral diagnostic identity.

---

# 49. Worker Control Messages

Initial protocol includes concepts such as:

```text
HELLO
INITIALIZE
READY

EXECUTE
RESPONSE

RELEASE_OUTPUT

PING
PONG

SHUTDOWN
SHUTDOWN_ACK
```

The protocol remains intentionally small.

> **Decision 2026-10-02 (agent, M3 step 5; the spec does not say what the worker does with input it cannot use): the worker loop.** `backend/ml/worker/loop.py` serves the protocol: HELLO, wait for INITIALIZE (at this protocol version), READY, then EXECUTE, RELEASE_OUTPUT, PING until SHUTDOWN (acknowledged) or the parent goes away (a closed connection). Every EXECUTE gets exactly one response and none of these stops the worker: a request that does not parse is answered under its own `request_id` (or `unknown` if it has none) with `INVALID_REQUEST`, `UNSUPPORTED_PROTOCOL_VERSION` or `SHARED_MEMORY_INVALID`; an operation with no handler is `COMPONENT_NOT_AVAILABLE`; a handler that raises is `INFERENCE_FAILED` (or `OUT_OF_MEMORY`, or the code of a `WorkerError`/`ContractError` it raised, such as `SHARED_MEMORY_UNAVAILABLE`). Answering is total: a failure that cannot even be described is still answered (`INTERNAL_WORKER_ERROR`), a failure message is cut to 500 characters, and a result that does not answer its request (an index that was not asked about) is an error, never a response the parent would have to refuse. A stream the worker cannot follow (an unreadable frame, or a frame a parent does not send, such as READY or a second INITIALIZE) ends the worker rather than being guessed at, and so does a connection that fails on a read or on a write; every way of leaving says why on the worker's standard error, because from outside a closed pipe is all anyone sees. The worker has no timeout of its own: the supervisor ends a worker that does not answer. RELEASE_OUTPUT has no acknowledgement, and the worker handles frames strictly in order, so a parent must read a request's RESPONSE before sending that request's RELEASE_OUTPUT. The segments a request's result is carried in are kept until RELEASE_OUTPUT for that request; a request that fails releases at once what it made, and never what other requests made; everything still owned is released when the worker leaves, however it leaves.

---

# 50. Worker Failure

Failure levels are distinct:

```text
operation failure
component/runtime failure
worker/process failure
```

Operation failures return MLResponse errors.

Component/runtime failures may trigger backend fallback.

Worker/process failure is handled by MLSupervisor.

The supervisor may perform bounded automatic restart.

Crash loops transition ML capability to FAILED/UNAVAILABLE rather than restarting forever.

> **Decision 2026-10-02 (agent, M3 step 5; the spec leaves the policy open): the supervisor.** `backend/ml/supervisor/supervisor.py` owns one worker process (started with the `spawn` method, killed with its whole process tree on Windows). A request that the worker answers, even with an ERROR, is returned and changes nothing; a worker that dies, does not answer within the request timeout, or breaks the protocol is **killed** and the call raises `WorkerFailedError` (state `UNAVAILABLE`). The next call starts a new worker, unless there have been more than `max_restarts` such failures inside `restart_window` seconds: that is a crash loop, the state is `FAILED`, every call raises `MLUnavailableError` without starting anything, and only an explicit `reset()` allows another try (stopping does not forgive it). A request that was in flight when the worker failed is not retried by the supervisor, and a request is only ever sent to a worker just seen to be alive. A failed handshake counts as a failure like any other. One request runs at a time; the state is `BUSY` while it does. `stop()` asks for SHUTDOWN, waits for the acknowledgement for at most the shutdown timeout, and kills the worker if there is none. The timeouts, the restart limit and the window have no defaults: they are the caller's measured choices. A worker whose parent is killed notices the closed pipe and ends itself, freeing the segments it made.

---

# 51. StorageManager

Core rule:

> SQLite owns meaning. The filesystem owns bytes. StorageManager is the controlled boundary between them.

StorageManager owns:

- managed imports
- referenced-file inspection
- artifact creation
- byte access
- streaming
- range reads
- integrity verification
- relink verification
- managed physical deletion
- temporary workspaces
- storage usage
- conservative cleanup

StorageManager does not decide:

- whether a Source should be deleted
- whether an Identity should be forgotten
- which face should represent a Person
- whether Evidence should be retained
- whether a ProcessingRun succeeded

---

# 52. Storage Modes

```text
MANAGED
REFERENCED
```

MANAGED means application-owned bytes.

REFERENCED means external user-owned bytes.

The application may delete MANAGED bytes when domain rules permit.

The application never deletes REFERENCED originals.

---

# 53. Artifact Metadata

Conceptual Artifact metadata includes:

```text
id
kind
storage_mode
availability
content_type
size
hash
storage key or referenced location
created_at
```

Ordinary feature code should not depend on absolute physical paths.

Managed storage uses stable application-controlled storage keys.

---

# 54. Artifact Kinds

Initial conceptual kinds:

```text
SOURCE_ORIGINAL
THUMBNAIL
FACE_CROP
PREVIEW
EXPORT
```

Runtime/model artifacts remain under the specialized runtime package layer.

---

# 55. Managed Artifact Creation

Recommended durable pattern:

```text
Transaction 1
→ Artifact PENDING
→ commit

Filesystem
→ write temp
→ flush/close
→ verify/hash
→ atomic rename

Transaction 2
→ Artifact AVAILABLE
→ commit
```

Never write directly to final destination.

---

# 56. Managed Source Import

Recommended flow:

```text
reserve Artifact(PENDING)
→ commit

StorageManager copies/hash/verifies/finalizes

Artifact → AVAILABLE
create Source
→ commit

return Source
```

A Source is not normally exposed as successfully imported before its managed original is ready.

---

# 57. Referenced Source Import

```text
inspect external file
→ validate
→ probe media
→ collect fingerprint metadata

short transaction
→ Artifact(REFERENCED, AVAILABLE)
→ Source
→ commit
```

The external file may later become missing.

That is handled by availability state rather than corrupting Source history.

---

# 58. Artifact Availability

Conceptual availability includes:

```text
AVAILABLE
MISSING
```

Additional implementation states may include:

```text
PENDING
FAILED
DELETING
```

`RELOCATED` may be used only if it proves useful as an explicit recovery state.

Exact persisted enums are finalized in the persistence design.

---

# 59. Relinking

Relinking a referenced Source must verify that the selected candidate represents the expected underlying media.

Selecting genuinely different media is replacement, not relinking.

V1 does not automatically scan entire disks looking for missing files.

---

# 60. Recycle vs Permanent Delete

Logical recycle is primarily database state.

Files are not normally physically moved merely because a Source was recycled.

Permanent deletion is a separate explicit operation.

For managed artifacts:

```text
durable deletion intent
→ physical deletion
→ metadata finalization
```

For referenced artifacts:

```text
remove application metadata/reference
→ external original remains untouched
```

---

# 61. RepresentationIndex

RepresentationIndex is the application-facing ANN boundary.

It accelerates candidate retrieval.

It does not own recognition truth.

Conceptual methods:

```text
search
add
remove
contains
status
verify
statistics
```

Rebuild orchestration belongs to a higher-level IndexRebuildService.

---

# 62. What Gets Indexed

The ANN index contains durable representations eligible for recognition retrieval.

The canonical application pointer is:

```text
representation_id
```

not:

```text
person_id
identity_id
```

Multiple representations may belong to one Identity.

Unknown Identities may be indexed.

---

# 63. Index Search

Conceptually:

```text
search(
    representation_space_id,
    query_vector,
    limit
)
```

returns technical matches such as:

```text
representation_id
distance/raw score
```

The index does not return:

```text
recognized = true
Person
calibrated confidence
final Identity decision
```

---

# 64. Recognition Pipeline

```text
query representation
      ↓
RepresentationIndex
      ↓
candidate representation IDs
      ↓
authoritative SQLite revalidation
      ↓
current Identity associations
      ↓
RecognitionService
      ↓
RecognitionCalibrationProfile
      ↓
RecognitionAssessment
```

ANN distance is not recognition confidence.

---

# 65. Index States

```text
UNAVAILABLE
INITIALIZING
READY
DEGRADED
REBUILDING
FAILED
```

An empty valid index can be READY with zero vectors.

Known-invalid or corrupt indexes must not silently serve recognition.

---

# 66. Index Rebuild

USearch is rebuildable from authoritative SQLite representations.

Flow:

```text
Job(REBUILD_INDEX)
→ read authoritative representations
→ build temporary index
→ verify
→ atomic replacement
→ reconcile pending operations
→ READY
```

V1 may reject searches for a RepresentationSpace while its index is rebuilding.

Zero-downtime dual-index rebuilding is not required initially.

---

# 67. IndexOperation

SQLite and USearch cannot share a transaction.

Therefore every durable change requiring ANN mutation records an IndexOperation in the same SQLite transaction as the authoritative change.

```text
BEGIN
→ domain change
→ representation change
→ IndexOperation
COMMIT

then:

IndexCoordinator
→ USearch
→ mark IndexOperation APPLIED
```

---

# 68. IndexOperation Types

Initial types:

```text
ADD
REMOVE
```

No UPDATE is required initially.

Representations should normally be treated as immutable.

Replacement means:

```text
REMOVE old
ADD new
```

---

# 69. IndexOperation States

Initial states:

```text
PENDING
APPLIED
FAILED
```

Transient failures generally remain PENDING with attempt/error metadata.

A persistent PROCESSING state is not required initially.

---

# 70. IndexOperation Idempotency

Operations must be replay-safe.

ADD means:

> Ensure the authoritative representation is present in the index.

REMOVE means:

> Ensure it is absent.

After a crash, a PENDING operation may have already modified USearch.

Replaying it must remain safe.

---

# 71. IndexCoordinator

IndexCoordinator is the sole normal owner of index mutation.

Responsibilities:

```text
load pending operations
revalidate current authoritative state
apply index changes
record attempts/errors
mark operations APPLIED
monitor health/backlog
trigger/suggest rebuild when appropriate
```

Feature modules do not directly mutate USearch.

---

# 72. Runtime Component Model

Runtime/model concepts remain separate:

```text
Component
    ↓
ComponentVersion
    ↓
ModelExport
    ↓
RuntimeVariant
```

Alongside:

```text
RepresentationSpace
RecognitionCalibrationProfile
RuntimePackage
```

---

# 73. Component

A Component is a logical ML capability.

Examples:

```text
FACE_DETECTOR
FACE_REPRESENTATION
FACE_QUALITY
```

A CUDA implementation and CPU implementation are not separate Components merely because their execution differs.

---

# 74. ComponentVersion

ComponentVersion represents a specific semantic implementation.

It owns compatibility information for:

```text
input contract
output contract
preprocessing
postprocessing
representation space where applicable
```

Preprocessing is part of model semantics.

It must not be treated as unrelated utility code.

---

# 75. ModelExport

ModelExport represents a concrete executable model artifact.

Examples:

```text
ONNX FP32
ONNX FP16
ONNX INT8
TensorRT FP16
```

It contains integrity metadata such as:

```text
hash
size
format
precision
component version
```

---

# 76. RuntimeVariant

RuntimeVariant answers:

> How is this export executed?

Examples:

```text
ONNX FP16 + CUDA
ONNX FP32 + DirectML
ONNX FP32 + CPU
TensorRT FP16 + TensorRT
```

RuntimeVariant is execution configuration, not semantic model identity.

---

# 77. Calibration

RecognitionCalibrationProfile interprets similarity behavior for recognition.

It is separate from:

```text
USearch
ModelExport
RuntimeVariant
```

Calibration compatibility is explicit.

A heavily quantized runtime must not automatically reuse another runtime's calibration unless evaluation establishes compatibility.

---

# 78. RuntimePackage

RuntimePackage is a tested installable set of compatible runtime variants and artifacts.

Conceptually:

```text
RuntimePackage
├── manifest
├── detector runtime
├── representation runtime
├── optional quality runtime
├── compatibility requirements
└── integrity metadata
```

Packages may share content-addressed artifacts.

---

# 79. Runtime Package States

```text
INSTALLING
AVAILABLE
INVALID
REMOVING
```

AVAILABLE does not mean active.

---

# 80. Runtime Installation

Runtime installation is normally asynchronous:

```http
POST /api/v1/runtime/packages/{package_id}/install
```

creates:

```text
Job(INSTALL_RUNTIME)
```

Flow:

```text
resolve manifest
→ compatibility check
→ obtain/stage artifacts
→ verify hashes
→ validate exports
→ smoke test
→ AVAILABLE
```

Partial installation must never be treated as usable.

---

# 81. Runtime Activation

```http
POST /api/v1/runtime/packages/{package_id}/activate
```

Activation changes preferred runtime configuration for future work.

It does not rewrite active ProcessingRun snapshots.

Existing worker model sessions may be lazily replaced where safe.

A full worker restart is required only when the runtime implementation genuinely requires one.

---

# 82. Runtime Fallback

Normal preference on compatible Windows/NVIDIA hardware may be:

```text
CUDA
→ DirectML
→ CPU
```

but fallback order is resolved from:

- hardware
- installed packages
- component compatibility
- calibration compatibility
- user preference

It is not assumed universally.

---

# 83. Worker Fallback Rule

The ML worker never silently changes provider.

Example:

```text
CUDA request
→ runtime error
→ MLResponse ERROR
→ FastAPI fallback policy
→ new ExecutionSegment if execution environment changes
→ new request using DirectML
```

This preserves truthful provenance.

---

# 84. ExecutionSegment

ExecutionSegment represents a period of stable actual execution configuration.

It records concepts such as:

```text
processing_run_id
sequence
runtime package
runtime variants
provider/device
calibration
started_at
finished_at
fallback reason
```

A new segment is created for meaningful provenance changes such as:

- runtime/provider fallback
- runtime package change
- component version change
- calibration profile change
- resume after interruption

A batch-size reduction using the same semantic/runtime configuration does not require a new segment.

---

# 85. Runtime API

```http
GET /api/v1/runtime/status
GET /api/v1/runtime/packages
GET /api/v1/runtime/packages/{package_id}
GET /api/v1/runtime/components
GET /api/v1/runtime/components/{component_id}
GET /api/v1/runtime/capabilities

POST /api/v1/runtime/packages/{package_id}/install
POST /api/v1/runtime/packages/{package_id}/activate
POST /api/v1/runtime/packages/{package_id}/remove

POST /api/v1/runtime/smoke-test
```

Normal inference remains fully local once required runtime packages are installed.

---

# 86. Settings API

Persistent user settings are grouped:

```http
GET   /api/v1/settings/processing
PATCH /api/v1/settings/processing

GET   /api/v1/settings/storage
PATCH /api/v1/settings/storage

GET   /api/v1/settings/runtime
PATCH /api/v1/settings/runtime
```

Settings are typed.

The system does not use an unrestricted key-value settings API.

---

# 87. Settings Storage

Persistent user settings live in SQLite.

`.env` and environment variables are for:

- development
- CI
- startup/developer overrides

They are not the ordinary production user settings mechanism.

---

# 88. Settings Resolution

General precedence:

```text
Application defaults
        ↓
Persistent user preferences
        ↓
Operation-specific semantic override
        ↓
Capability/runtime resolution
        ↓
Resolved configuration
```

Hardware constrains what can execute.

It does not silently rewrite stored user preference.

---

# 89. ProcessingConfigurationSnapshot

When a ProcessingRun is created, its resolved configuration is frozen.

```text
settings
+
component versions
+
calibration
+
command options
+
runtime policy
        ↓
ConfigurationResolver
        ↓
ProcessingConfigurationSnapshot
```

The snapshot is immutable.

> **Decision 2026-10-04 (owner; issue 98):** `ProcessingRequestV1` explicitly selects detector
> and embedder component versions/exports, intended representation space, calibration or
> interpretation, runtime/fallback policy, crop and quality policy, decision policy, and
> command-specific options. Unsupported request or nested-policy schema versions fail closed.
> The resulting snapshot preserves immutable catalog facts as well as IDs; actual execution stays
> on execution segments and output `runtime_variant_id` records.
> M3 implements only `UNCALIBRATED` / `COSINE_UNCALIBRATED`; a profile selection is rejected
> until its interpretation can be executed end-to-end, rather than freezing a misleading intent.

Settings changed after Job creation affect future runs, not the queued or active run.

---

# 90. Requested vs Actual Configuration

```text
ProcessingConfigurationSnapshot
→ requested/resolved configuration

ExecutionSegment
→ actual execution
```

Example:

```text
Snapshot:
prefer CUDA
allow fallback

Segment 1:
CUDA

Segment 2:
DirectML
fallback reason = CUDA_OOM
```

Both are preserved.

---

# 91. Configuration Snapshot Rules

Snapshots:

- are immutable
- have a schema version
- store resolved mutable values
- reference immutable/versioned entities where appropriate

Do not merely store a pointer to the current mutable settings row.

Historical processing must remain interpretable after settings change.

---

# 92. Internal Backend Boundaries

The backend is feature-oriented.

Recommended high-level structure:

```text
backend/app/
├── api/
├── core/
├── sources/
├── processing/
├── identities/
├── people/
├── memory/
├── search/
├── jobs/
├── runtime/
├── settings/
├── cameras/
├── infrastructure/
│   ├── db/
│   ├── storage/
│   ├── media/
│   ├── indexing/
│   ├── events/
│   ├── resources/
│   └── diagnostics/
└── ml/
    ├── contracts/
    ├── client/
    ├── supervisor/
    └── worker/
```

Do not force every feature to contain the same set of files.

Create structure only when responsibilities justify it.

---

# 93. Route Boundary

Routes:

```text
validate HTTP request
→ call query/use case
→ map result
→ return response
```

Routes do not contain:

- SQLAlchemy business queries
- filesystem operations
- USearch operations
- ML inference
- identity reasoning
- transaction orchestration

---

# 94. Command and Query Separation

The application maintains conceptual command/query separation without introducing a formal CQRS framework.

Queries read authoritative state.

Commands request domain transitions.

A feature may use:

```text
service.py
→ mutations/use cases

queries.py
→ optimized read projections
```

when useful.

No CommandBus is required.

---

# 95. Use Cases

Cross-subsystem workflows should have explicit application use cases.

Examples:

```text
ImportSourceUseCase
ProcessSourceUseCase
MergeIdentitiesUseCase
SplitIdentityUseCase
ForgetIdentityUseCase
FaceSearchUseCase
AssignIdentityToPersonUseCase
```

Simple feature-local mutations may remain normal service methods.

---

# 96. Use-Case Composition Rule

Top-level use cases should not recursively compose other top-level use cases as workflow building blocks.

Instead, they share lower-level:

- repositories
- domain helpers
- infrastructure capabilities

This avoids:

- nested transaction ownership
- circular workflows
- hidden side effects

---

# 97. RecognitionService

RecognitionService owns:

```text
ANN candidate retrieval
→ authoritative candidate revalidation
→ candidate grouping
→ similarity interpretation
→ calibration
→ RecognitionAssessment
```

It does not create:

- Identity
- Person
- Evidence
- associations

---

# 98. IdentityReasoner

IdentityReasoner consumes:

```text
Observation
Representation
RecognitionAssessment
current memory context
```

and proposes a domain decision such as:

```text
associate existing Identity
create new Identity
uncertain/provisional outcome
```

It does not independently commit database state.

Its proposal is revalidated before semantic commit.

---

# 99. Repositories

Repositories focus on authoritative persistence mechanics.

They may:

```text
query
add
update
delete
flush
refresh
perform persistence-specific operations
```

They generally do not:

```text
commit
open independent business transactions
mutate USearch
write filesystem artifacts
run ML
emit WebSocket events
coordinate cross-feature workflows
```

No generic CRUD BaseRepository is required.

---

# 100. SQLAlchemy Models

SQLAlchemy models are persistence models.

The architecture does not require a duplicate domain class, DTO, mapper, and persistence model for every table.

Explicit domain/value objects are introduced only where meaningful behavior or invariants justify them.

---

# 101. Query Projections

Read queries may use purpose-built joins/projections.

For example, People list may efficiently retrieve:

```text
Person
representative face
identity count
occurrence count
source count
```

in optimized SQL.

Do not introduce N+1 queries merely to preserve repository purity.

---

# 102. Internal Events

The application may use a typed in-process event bus for:

- notifications
- cache invalidation
- WebSocket projection
- operational reactions

Core workflow correctness must not depend on hidden event handlers.

For example, Identity merge itself must update authoritative state explicitly.

An `IdentityMerged` event may then notify other non-authoritative consumers.

---

# 103. Transaction Ownership

The application/use-case layer owns transaction boundaries.

Repositories participate in the transaction provided by the caller.

Repositories generally do not call `commit()`.

`flush()` is allowed when required.

---

# 104. Transaction Pattern

General mutation pattern:

```text
1. PREPARE
   ├── compute
   ├── IO
   ├── ML
   └── construct proposal

2. BEGIN SHORT TRANSACTION

3. REVALIDATE

4. MUTATE AUTHORITATIVE STATE

5. RECORD DURABLE FOLLOW-UP INTENT

6. COMMIT

7. POST-COMMIT
   ├── wake coordinators
   ├── cleanup
   ├── publish events
   └── WebSocket notification
```

---

# 105. Expensive Work Outside Transactions

Do not hold DB transactions while performing:

- media decoding
- ML inference
- ANN search
- FFmpeg work
- large hashing
- file copies
- runtime downloads
- long cleanup

Compute first.

Then perform a short transaction.

---

# 106. Optimistic Revalidation

Long-running computation does not lock semantic entities.

Instead:

```text
compute proposal
→ begin transaction
→ reload relevant authoritative state
→ validate assumptions
→ persist or reconcile
```

Potential checks include:

```text
entity still exists
entity not forgotten
entity not superseded
association unchanged
source still active
representation still eligible
```

This avoids long locks.

---

# 107. Session Lifetime

SQLAlchemy sessions are short-lived.

Never retain a session for:

- an entire movie job
- a camera session
- the lifetime of the application

Long-running handlers carry durable IDs/value objects and open fresh sessions when persistence is required.

Do not carry live ORM objects across long processing boundaries.

---

# 108. Filesystem Transaction Boundary

SQLite and the filesystem cannot share a transaction.

Managed durable artifact creation therefore uses:

```text
reserve metadata
→ commit

write temp
→ verify
→ atomic rename

finalize metadata
→ commit
```

Managed deletion uses:

```text
durable deletion intent
→ commit

physical deletion

finalize metadata
→ commit
```

Recovery reconciles incomplete states.

---

# 109. Index Transaction Boundary

SQLite and USearch cannot share a transaction.

Therefore:

```text
authoritative DB mutation
+
IndexOperation
→ same SQLite transaction
→ commit

USearch mutation
→ after commit
```

The IndexOperation makes synchronization recoverable.

---

# 110. Post-Commit Reliability Rule

Every required post-commit side effect must be either:

```text
recoverable from durable state
```

or:

```text
safe to lose
```

Examples:

```text
Index wake
→ recoverable from IndexOperation

Scheduler wake
→ recoverable from QUEUED Job

Managed deletion
→ recoverable from deletion state

WebSocket notification
→ safe to lose

cache invalidation
→ reconstructible
```

---

# 111. Job Creation Transaction

Processing command:

```text
BEGIN
→ validate Source
→ create ProcessingConfigurationSnapshot
→ create ProcessingRun
→ create Job
COMMIT

then:
→ wake scheduler
```

If scheduler wake is lost, the durable QUEUED Job is rediscovered.

---

# 112. Processing Persistence Transaction

After expensive ML/recognition work:

```text
BEGIN
→ revalidate
→ Observation
→ Representation
→ Identity/association
→ Evidence
→ Occurrence where applicable
→ IndexOperation
COMMIT
```

Then IndexCoordinator converges USearch.

---

# 113. Job Completion Transaction

A processing Job becomes COMPLETED only after its authoritative results are settled.

Conceptually:

```text
BEGIN
→ finalize ProcessingRun
→ finalize ExecutionSegment
→ finalize checkpoint
→ Job COMPLETED
COMMIT

then:
→ notify
```

---

# 114. Merge Transaction

Identity merge is one authoritative transaction:

```text
prepare merge plan

BEGIN
→ reload/revalidate
→ select survivor
→ reconcile Person relationship
→ update associations
→ update evidence/memory
→ record correction
→ create required IndexOperations
→ supersede merged Identity
COMMIT

then:
→ wake index
→ notify
```

No partial merge should become visible.

---

# 115. Split Transaction

```text
prepare split

BEGIN
→ revalidate
→ create new Identity
→ move selected associations
→ update memory
→ record correction
→ create IndexOperations
COMMIT
```

Again, no partial split.

---

# 116. Forget Transaction

```text
prepare forget plan

BEGIN
→ revalidate
→ update Identity/memory state
→ retire representation eligibility
→ record correction/history
→ create REMOVE IndexOperations
→ create required artifact deletion intent
COMMIT

then:
→ index reconciliation
→ physical managed cleanup
→ notifications
```

Authoritative forgetting happens before physical cleanup.

A cleanup failure must not cause the forgotten identity to remain recognizable.

---

# 117. SQLite Configuration

The persistence implementation must use:

```text
SQLite WAL
foreign keys enabled
busy timeout
short transactions
bounded connection behavior
```

Exact SQLAlchemy engine/session configuration is defined in the persistence implementation document.

---

# 118. First Vertical Slice Contract

The first implementation target is intentionally narrow.

## Import one image

```text
POST /sources/import
→ Artifact
→ Source
```

## Process it

```text
POST /sources/{id}/process
→ ProcessingRun
→ ConfigurationSnapshot
→ Job
```

## Execute

```text
decode image
→ DETECT_FACES
→ GENERATE_REPRESENTATIONS
→ RepresentationIndex search
→ RecognitionService
→ RecognitionAssessment
→ IdentityReasoner
```

## Persist

```text
Observation
Representation
Identity / association
Evidence
IndexOperation
```

## Index

```text
IndexCoordinator
→ USearch
→ IndexOperation APPLIED
```

## Complete

```text
ProcessingRun COMPLETED
ExecutionSegment finalized
Job COMPLETED
```

## Display

Frontend retrieves:

```text
Source
People Found
Identities
Observations
processing status
```

---

# 119. Explicitly Deferred Capabilities

The first vertical slice does not require:

- movie processing
- camera processing
- tracking
- retraining
- natural-language search
- TensorRT
- multiple heavy workers
- sophisticated scheduler
- advanced runtime installer UI
- automatic disk-wide relinking
- zero-downtime index rebuilding
- elaborate configuration profiles

The contracts should permit these later without requiring them now.

---

# 120. Hard Architectural Invariants

The following are implementation rules, not suggestions.

### Identity and memory

```text
Sources contain observations.

Identities represent persistent visual subjects.

People represent semantic human identity.

Evidence connects observations/representations to identity decisions.

Model output is evidence, not authoritative truth.
```

### Search

```text
Query != Ingest.

Face search is ephemeral by default.

Search must not mutate memory merely because recognition succeeded.
```

### Persistence

```text
SQLite is authoritative.

USearch is derived.

Filesystem owns bytes, not meaning.

Index loss must not cause memory loss.
```

### Transactions

```text
Use cases own transaction boundaries.

Repositories generally do not commit.

Long Jobs are not DB transactions.

Expensive computation stays outside DB transactions.

Semantic assumptions are revalidated before commit.
```

### Indexing

```text
SQLite changes first.

IndexOperation is committed with authoritative changes.

USearch changes after commit.

Index operations are idempotent.
```

### Storage

```text
Managed files may be deleted only through explicit domain decisions.

Referenced external originals are never deleted.

Durable artifact writes use temp + verification + atomic finalization.

Logical recycle does not require physical file movement.
```

### ML

```text
Worker performs bounded compute.

Worker does not own application truth.

Worker does not access SQLite.

Worker never silently changes runtime provider.

Runtime fallback is explicit and visible.
```

### Jobs

```text
Jobs are durable before scheduling.

Pause/cancel are cooperative.

PAUSED means safe durable resume state exists.

Retry creates a new Job attempt.

No fake progress percentages.
```

### Configuration

```text
Persistent settings live in SQLite.

Processing configuration is resolved when the command is accepted.

ProcessingConfigurationSnapshot is immutable.

Settings changes do not mutate existing runs.

ExecutionSegment records actual execution.
```

### Events

```text
REST is authoritative.

WebSocket is notification.

Required durability never depends solely on in-memory events.

Reconnect/gap means REST refetch.
```

---

# 121. Implementation Philosophy

The application should prefer:

```text
explicit code
small clear services
short transactions
typed contracts
recoverable state
idempotent reconciliation
feature-oriented organization
measured optimization
```

over:

```text
framework ceremony
generic abstractions
distributed-system patterns without need
hidden event workflows
service-to-service call chains
premature optimization
```

The architecture should remain understandable enough that a developer can predict where a behavior belongs.

---

# 122. Relationship to Other Architecture Documents

This document should be read alongside:

```text
Product Definition & Requirements
Identity & Memory Model
Processing Architecture
Universal Search & Retrieval Architecture
ERD.md
IMPLEMENTATION_ARCHITECTURE.md
```

This document specifically owns:

```text
external REST contracts
WebSocket contracts
ML IPC contracts
SharedMemory ownership
StorageManager boundary
RepresentationIndex boundary
IndexOperation behavior
Job/progress behavior
runtime/component contracts
settings/configuration contracts
internal use-case boundaries
transaction ownership
```

Concrete table definitions, SQLAlchemy mappings, indexes, constraints, migration mechanics, and session configuration belong in the next persistence implementation document.

Concrete detector, representation, quality, preprocessing, calibration, benchmarking, and evaluation decisions belong in the ML components/evaluation document.

---

# 123. Status

```text
API & Internal Contracts: LOCKED FOR IMPLEMENTATION DESIGN

REST Resource Structure                    LOCKED
Command / Query Endpoints                  LOCKED
API Schemas                                LOCKED
Error Contract                             LOCKED
Pagination                                 LOCKED
Media Delivery                             LOCKED
WebSocket Envelope                         LOCKED
MLRequest                                  LOCKED
MLResponse                                 LOCKED
ML Operations                              LOCKED
SharedMemory Ownership                     LOCKED
Worker Lifecycle                           LOCKED
StorageManager                             LOCKED
RepresentationIndex                        LOCKED
IndexOperation                             LOCKED
Jobs / Progress                            LOCKED
Runtime Packages / Components              LOCKED
Settings / Configuration                   LOCKED
Use-Case Boundaries                        LOCKED
Transaction Ownership                      LOCKED
```

The next architecture phase is:

```text
PERSISTENCE_IMPLEMENTATION.md
```

which maps these contracts and the existing ERD onto concrete:

```text
SQLAlchemy 2 models
SQLite tables
foreign keys
constraints
indexes
relationship loading
vector persistence
Job/Run/Segment persistence
Artifact lifecycle
IndexOperation persistence
Settings persistence
session management
WAL configuration
Alembic migrations
repository/query implementation
concurrency/revision strategy
recovery queries
```

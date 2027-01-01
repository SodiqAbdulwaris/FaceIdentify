# Daily-use improvements: decisions, done criteria and proof

Written 2026-12-29, before any code. The owner's notes that started this are in
[CONTINUATION_SECTIONS.md](CONTINUATION_SECTIONS.md), section 4. The Penpot mockups were dropped:
build in the app, in its current design.

## Owner decisions (2026-12-29)

1. **Batch start:** pictures start processing by themselves as they are imported. Videos wait for a
   click. A "Process all" button covers leftovers.
2. **Naming faces:** the app groups lookalikes, several faces can be selected and named together, and
   taking a face out of a group ("not this person") must be easy.
3. **Folder import and photo export:** practical safety. Import uses the same checks as picking files
   by hand and skips links and shortcuts. Export never overwrites a file. This replaces the
   retained-handle requirement in [FOLDER_BACKFILL_REMEDIATION.md](FOLDER_BACKFILL_REMEDIATION.md)
   for these two workflows only. Backfill stays blocked.
4. **Not now:** network search (#174), PDF search (#176), re-checking old photos, choosing GPU or CPU.

## Order

| Wave | Task | Owns | Starts when |
|---|---|---|---|
| 1 | A. Library batch and the cut-off button | `features/library/`, batch routes | now |
| 1 | B. Faces to name | a new screen and its routes | now |
| 1 | C. OneDrive warning when picking | `SetupPage` library step, `desktop/src-tauri/` | now |
| 2 | D. Small previews and faster imports | media routes, `useSourceImage`, import | A merged |
| 2 | E. Folder import, then export | folder routes, shell picker | A and C merged |
| 3 | F. Visual tidy-up | styling only | the others merged |

A and B both change the generated API files (`openapi.json`, `schema.d.ts`), `endpoints.ts` and the
test harness. Whichever merges second rebases and runs `npm run generate:api`; it never merges the
generated files by hand.

## A. Library batch

| Must be true | Proof |
|---|---|
| A1. Importing 80 pictures queues all 80 with no further click; processing begins before the import ends | API and frontend tests; the workflow end-to-end test |
| A2. Videos in the same import are not started | test with a mixed import |
| A3. The Library shows "12 of 80 done" for the batch being processed, not for the whole library, with failures counted separately, and it is still right after leaving the screen and coming back, and with more pictures than one page of the list. After a restart it says how many are left | frontend tests; API test of the counts with over 50 sources |
| A4. Stop cancels everything still queued and stops importing further files; the picture in hand ends safely; finished results stay | API test over queued, running and finished runs; frontend test |
| A5. After a restart the queue continues, and "Process all" picks up pictures never processed, stopped or failed, without queueing one twice | integration test that reopens the library; test of a repeated "Process all" |
| A6. If processing cannot start (no models yet), the import still succeeds and says so once | test with processing unavailable |
| A7. New cards appear as each file arrives, not after the last one | frontend test with a held import |
| A8. No card button is cut off at 960 and 1280 px, in every card state, and each is reachable by keyboard | screenshots at both widths and measured button edges |

## B. Faces to name

| Must be true | Proof |
|---|---|
| B1. One screen lists the unplaced faces of every visible picture, and none from recycled or deleted ones | API test |
| B2. Lookalikes appear as groups, decided by likeness alone: weak or differing suggestions never split one person; two faces from one picture are never in the same group; the order is the same each time | unit tests of the grouping rule |
| B3. Grouping saves nothing. Nobody is named until the person says so, and the screen calls it a suggestion, never a probability | test that the database is unchanged after reading; wording checked in a test |
| B4. One action takes a face out of a group; the rest stay selected and the face stays on the screen by itself | frontend test |
| B5. Selected faces can go to a suggested person, any person in the library, or one new person with a name, in a single all-or-nothing change | API tests, including one face that changed meanwhile: nothing is saved and the screen says so |
| B6. Each naming leaves the same correction history as naming one face today, and can be corrected afterwards | API test that compares the evidence and then moves a face |
| B7. The grouping rule's mistakes are measured, not assumed | aggregate mixed-group and split-person counts on the public evaluation sets, with the chosen limit and its reason |
| B8. It stays usable with 2,000 unplaced faces | timed test or script on synthetic vectors, figure recorded |
| B9. It works by keyboard alone | frontend test |

## C. OneDrive warning

| Must be true | Proof |
|---|---|
| C1. Picking a folder inside OneDrive warns at once, before anything is saved | Rust test and frontend test |
| C2. The person can pick another folder, or use it anyway | frontend test of both |
| C3. Cancelling leaves the saved library folder and the disk as they were | Rust test: no folder made, setting unchanged |
| C4. A folder outside OneDrive works as it does today, with no extra step | existing tests stay green |

## Every task

- Synthetic pictures and scratch library and state folders only. Never the owner's library.
- The affected suites, lint, type checks and `npm run test:e2e` pass, and CI passes on the exact head.
- An independent reviewer that did not write the change has looked at it and every finding is answered.
- The pull request says what could not be checked. The owner authorises each merge.
- Checks only the owner can do in the installed app are listed in the pull request, not claimed.

## Found by using the app, 2026-12-31

A test copy (name fix included) with 11 made-up pictures and one made-up video, used through its
window. The owner's library was not opened. Proposed order, not yet approved:

1. **Finish the name fix** (`feat/ask-when-name-exists`): review, pull request, merge.
2. **Faces in videos**
   - Every face to place on a video's page is a broken picture: `FaceCrop` loads the whole video
     file as an image. Other screens that draw a video face use the same component.
   - The page says "No faces were found in this video." above the faces it found.
   - Faces to name lists faces from pictures only (`Source.kind == IMAGE`).
   - Importing a video says "Imported 1 image." and nothing says it waits for Process.
3. **Faces to name, made quicker**
   - One "Who is this?" box that offers existing people while typing, instead of choosing between
     "Someone else in the library" and "A new person" first.
   - Unclear faces (tiny, strongly turned) in a closed section; an Ignore button that can be undone.
   - Open the whole picture from a face. Show the suggested person's face, not only "Person 58575D".
4. **Small things**
   - "A new person…" does not put the cursor in the name box.
   - "Checked by you." sits above a button that says "Check this face".
   - "Import images" also imports videos. The total in "4 of 5 done" grows during an import.

Then the earlier waves: small previews and faster imports, folder import and export, visual tidy-up.

# Faces to name: lookalike groups and naming many faces at once

- **Date:** 2026-12-29
- **Milestone:** the owner's daily-use list, task B ([plan](../plans/DAILY_USE_PLAN.md))
- **Status:** built and tested with synthetic data; not yet checked in the installed app

The owner has many group photos and had to open each picture to name the faces the app was unsure
about. **Faces to name** (main navigation) lists the unplaced faces of every visible picture
(active images; not recycled or deleted pictures, videos or cameras) in groups of lookalikes.

- **A group is a suggestion drawn on screen, never saved.** `GET /api/v1/faces-to-name` reads
  stored vectors and writes nothing (a test compares every table before and after). No provisional
  identity exists. The screen says "suggestion", calls a score a "similarity score" and says it is
  not a probability.
- **The rule** (`backend/app/recognition/lookalike_groups.py`): likeness alone decides the groups.
  Two groups join only if every pair of faces is at least 0.55 alike (no chains) and no two faces
  come from one picture. Pairs are tried most alike first, ties by id, so the same faces give the
  same groups in the same order. Vectors of different models are never compared. It works from at
  most 4,000 faces at a time (a matrix of every pair); the screen says when more exist. Groups are
  read 20 at a time; a face crop loads its picture only when near the screen.
- **Who a group is suggested to** (`group_suggestion`, worked out after grouping). What recognition
  stored for a face never decides the groups: an abstention keeps every candidate it considered
  with no minimum score (`accept_run.py`, decision `CONSIDERED`), so one stranger's faces each carry
  a different faint suggestion, and grouping by it split ten faces of one person (pairwise 0.78 or
  more) into five groups of two. Instead a face *clearly resembles* someone by the two cut-offs automatic
  matching uses, the owner-approved operating point in `backend/api/real.py`
  (`APPROVED_MATCHING`): its best candidate reaches the match threshold (0.45) and leads the next
  person by the margin (0.10). A group is offered the one person that every clear face names, if at
  least half the group's faces are clear; faces that resemble nobody clearly are neither for nor
  against. (Only those two cut-offs: automatic matching's other checks, such as detection quality,
  are not repeated.) Any clear disagreement (some faces Ada, even one Ben) offers nobody rather than hide it, and a
  group with no good suggestion shows none (the library picker and "a new person" remain). The
  "half" is a judgement, not a measurement. A face shows its own score for the suggested person
  only if it has one stored.
- **Taking a face out:** "Not this person" takes one face out of its group. The rest stay selected
  and the face stays on the screen by itself, without a score or a suggestion. This is screen
  state: nothing is saved, and a reload regroups it. Faces can also be unticked, and several groups
  can be picked and named together. Everything is reachable by keyboard.
- **Naming** (`POST /api/v1/faces-to-name/name`, up to 500 faces) gives the selected faces to a
  suggested person, to anyone in the library, or to one new person with a name, in **one
  transaction**. Each face goes through `resolve_representation`, so it keeps the history that
  naming it alone leaves (one `USER_CORRECTION` citing its abstention) and can be corrected the same
  way afterwards. For a new person the first face makes the identity and the rest join it, and
  `name_identity` names it once. If any face changed meanwhile (named elsewhere, picture deleted),
  nothing is saved: `409 FACES_CHANGED` lists them and the screen says nothing was saved.
- **Not done on purpose:** two faces of one picture that a person picks by hand together are not
  refused (the person decides); real small previews (a later task); the live recognition policy and
  the blocked backfill route are untouched.

## Choosing the limit (B7)

`uv run python -m evaluation.measure_lookalike_groups --datasets <evaluation/datasets>` reads the
stored vectors of the public sets in place (LFW, CelebA, the two Commons sets) and prints totals
only. It treats every vector as a face from its own picture.
Faces: LFW 1,150, CelebA 1,735, Commons (celebrities) 686, Commons (public domain) 228; all four
together 3,799 faces of 386 people (a name two sets share is one person). Mixed groups held two or
more people; "split" is a person whose faces fell in two or more groups.

Each face was then also given a noisy stored suggestion and grouped again as the screen does
(weak, different candidates; or a clear random person per face). Grouping takes no suggestion, so
the totals are identical in every set at every limit (checked line by line against the run without).
No group was offered a person by weak suggestions (0 of 1,167 groups at 0.55). With clear random ones
561 were: the 558 lone faces (each is offered its own random suggestion) and 3 groups where random
picks happened to agree.

| Limit | Groups | Mixed groups | Faces wrongly named | People split | Faces left alone |
|---|---|---|---|---|---|
| 0.30 | 545 | 4 | 6 | 83 of 386 | 145 |
| 0.40 | 659 | 3 | 4 | 135 | 231 |
| 0.50 | 929 | 3 | 3 | 233 | 402 |
| **0.55** | **1,167** | **2** | **2** | **294** | **558** |
| 0.60 | 1,461 | 1 | 1 | 329 | 786 |
| 0.70 | 2,329 | 1 | 1 | 374 | 1,603 |

Within each set, only the 228-face public-domain set ever mixed anyone (astronauts in similar
suits: 3 groups at 0.50, 1 at 0.60 and above, still 1 at 0.70, so not removable by a limit). I chose
**0.55**: mixed faces fall from 6 to 2, and each step up removes at most one more while lone faces
grow by 40% or more (0.60: 786). A person split over groups costs a click; a mixed group mislabels
faces. **Limits:** these are celebrity photographs; relatives and look-alike family members, the
likeliest real mixing, are in none of them, so a real library may mix more (hence "Not this person"
and the wording). CelebA's labels are the creators' and unverified by this project.

## B8: 2,000 unplaced faces

On synthetic 512-number vectors (150 people, 13 faces each), grouping 2,000 faces takes about 0.07
s on its own and the whole `GET` (read, decode, group, one page) about 0.3 s, measured in
`tests/unit/test_lookalike_groups.py` and `tests/integration/test_api_faces_to_name.py` (both fail
above 10 s). 4,000 faces that are all near copies of one another, each from its own picture, took
3.0 s; 4,000 unrelated faces 0.16 s. A contrived worst case, near copies spread over only 40
pictures (100 per picture, which one person's faces never do), took 29 s because every pair is
tried; real libraries, where a person has one face per picture, sit far below it.

## What the screen does with a face

- **Only a face whose crop has been drawn is named.** A face still loading (or in a card that never
  came near the screen) is not ticked and not counted; the button counts exactly the faces that
  will be sent, and the card says how many are still loading. A face whose picture failed (to
  fetch, or to draw, even after it loaded) says so and is named only if ticked on purpose.
- **A card is new when a face it did not show appears in it** (one the server added, or one an
  overlap between pages stopped hiding): its pick, typed name and chosen person are dropped, so a
  name is never given to faces that came in under it. Losing faces keeps them (one taken out, or
  named elsewhere: a reload that only removes faces keeps what was typed), and a dropped pick
  cannot come back. What is sent, and counted in the
  confirmation, is what was on the button when it was pressed.
- **The suggestion must still hold.** The response marks which faces clearly resemble the suggested
  person (`clear`). The screen applies the half rule again to the faces still being named, so after
  "Not this person" or unticking, "These are Ada" and the "Suggested" line go if the faces left do
  not carry her.
- **After a save** a status line says "Named 2 faces as Cara." and takes focus (the pressed button
  went with its card). It stays at the top of the view.

## Known limits

(Since 2026-12-31 the screen also lists faces found in videos:
[entry](2026-12-31-video-face-pictures.md).)

- Each page request groups all the faces again (about 0.3 s for 2,000). The screen reads every page
  at one moment and hides a face it has already shown, but a library that changes between two page
  reads can skip a group until "Reload the faces".
- The suggestion uses only the two cut-offs of automatic matching (best candidate at least 0.45,
  ahead of the next by 0.10). Its other checks are not repeated, and a neighbour that is itself
  unplaced does not count as a rival, though it is often the same person's other picture.
- A picture recycled in another window stays on this screen until a reload; the server already
  refuses to name it. A suggested identity that is linked to another person meanwhile still
  receives the faces, and the confirmation uses the label the screen had: the server checks only
  that the identity is active.
- Whether a crop was drawn or failed is remembered per face for the life of the screen; a picture
  replaced under it would need a reload (an imported original never changes).
- With thousands of near-identical faces grouping tries every pair (29 s for a contrived 4,000),
  and the full originals of the pictures scrolled past stay in memory until small previews exist
  (a later task).
- When a database write fails, the diagnostic log (not the reply) can hold the bound values,
  including a typed name. That is how every write already logs; it was not changed here.

## Checks

Backend: `tests/unit/test_lookalike_groups.py`, `tests/integration/test_api_faces_to_name.py`,
`test_api_corrections.py`. Frontend: `features/faces/FacesToNamePage.test.tsx`. The generated API
files changed with the two routes; whoever merges second runs `npm run generate:api`.

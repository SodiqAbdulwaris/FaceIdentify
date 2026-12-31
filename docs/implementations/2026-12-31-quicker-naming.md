# Faces to name, made quicker

- **Date:** 2026-12-31
- **Milestone:** the owner's daily-use list ([plan](../plans/DAILY_USE_PLAN.md))
- **Status:** built; tested with synthetic data and on copies of 80 of the owner's photographs

- **Naming someone teaches the screen.** A face used to keep only the people it was compared with
  when its picture was processed, so naming A never offered A for A's other groups. The screen now
  compares the unplaced faces with everyone in the library each time it is read
  (`backend/app/recognition/known_people.py`), by the two cut-offs automatic matching uses (0.45,
  ahead of the next person by 0.10). It is still only a suggestion: nothing is placed without a
  click. Groups with a suggestion come first. This replaces the stored hints here; a picture's own
  page still uses them.
- **One box, "Who is this?"** (`WhoIsThis.tsx`) shows the people whose name has what is typed, with
  a small picture of each, then "New person called ...". Enter goes to the first choice and saves
  nothing by itself, so half a name does not become a person.
- **Unclear faces** wait in a closed section: a group is there when every face in it is unclear and
  nobody is suggested for it. Unclear is a box under 50 px on its shorter side, a detector score
  under 0.70, or a nose more than half an eye distance from the middle of the eyes
  (`backend/app/recognition/face_clarity.py`).
- **Ignore** puts faces aside, with Undo, and "Ignored faces" puts them back at any time
  (`POST /api/v1/faces-to-name/ignore`; revision `0013`, `representations.ignored_at`). It only
  hides them here: they are kept, searched and nameable. A re-check of the picture makes new faces,
  which are not ignored.

## Measured on 80 photographs (381 unplaced faces; counts only were kept)

| | Before | After |
|---|---|---|
| Groups in the main list | 211 | 128 (83 more in the closed section) |
| Working through the main list | a name for every group | 70 names typed, 75 groups accepted with one click |
| A reading of the screen | not measured | 0.1 s |

A face past any of the three "unclear" limits resembled a face in another picture (0.45 or more)
about 20% of the time; a clear one 80% to 95%. The photographs hold bursts of the same scene, so
these rates are specific to them. Nobody checked whether the accepted suggestions were right.

## Not covered

- A camera's faces are still placed on the camera's own screen.
- The limits were not tuned on another set of pictures.

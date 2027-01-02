# The "One question at a time" look

- **Date:** 2027-01-02
- **Status:** built, waiting for the owner to look at it
- **Asked:** the owner chose look 3 of three sketches. The look is described in
  [DESIGN.md](../guides/DESIGN.md)

## What must be true

1. Every screen has the teal panel with the menu, and the title or number of that screen.
2. Faces to name shows one group at a time, large, with how many faces are left and who comes next.
   Naming, taking a face out, unticking, ignoring, undoing and skipping all work there.
3. Everything the old screens could do is still there, including naming several groups together
   (**Show all groups**), and the tests that describe it still pass.
4. Nobody is named without a person choosing it, and only faces whose picture was drawn are named.
5. The Library's totals are counted by the backend, not guessed from the pages loaded so far.
6. It works at 1280 x 800 and at the smallest window, 960 wide, by keyboard, with readable contrast.

## What is different from the sketch

- No **Save name** button. Typing shows the people whose name matches and "New person called ...",
  and choosing one saves. This is how it worked before, so that half a name never becomes a person.
- "Perhaps" shows the one person the app suggests, when there is one. It does not guess at others.
- Library photos keep their name, status and buttons under them.

## What the review changed

- The question stays when a reload puts another group first, and nobody can move on while an answer
  is being saved, so a failure is always shown.
- A face counts as seen only once it is on the screen above the answer. The card says how many are
  still to be scrolled to, and the button says how many it names.
- In a low window the answer is below the faces instead of staying in view over them.
- The row of people looks through up to 250 identities for named ones.

## Results

- Backend: 4,484 tests passed, 100% covered. Window: 404 passed. End to end: 4 passed.
- By eye on a scratch library of public pictures, with the real models, at 1280 x 800 and 960 x 600:
  Library (also while processing), recycle bin, Faces to name (both ways, with and without a
  suggestion), People, a person, a photo, a video before processing, Search, Setup, Cameras (empty).
- Not checked: the packaged window, a camera that is on, a processed video by eye, a screen reader,
  and Windows display scaling.

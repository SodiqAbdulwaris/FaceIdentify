# Could the recognition settings be better?

- **Date:** 2027-01-02
- **Status:** measured; **no setting was changed**. One idea, holding back very blurred faces, is
  promising and not built
- **Asked:** better calibration of face detection and recognition (the owner, 2027-01-01)

Public face sets on the owner's laptop (labels are the sets' own) and a scratch copy of 80 of the
owner's photographs (404 faces; counts only were kept). The approved point is a match at 0.45 with a
lead of 0.10 over the next person ([decision](2026-10-15-enable-automatic-acceptance.md)).

## Small and blurred faces

600 people of LFW, one photograph remembered and one asked, and the same pictures shrunk or blurred
(`evaluation/measure_unclear_faces.py --people 600`). In each row both pictures were changed in the same way.
"Strangers matched" has the face's own person taken out. About 490 people had a usable pair.

| Both pictures | Recognised | Matched to someone else | Strangers matched |
|---|---|---|---|
| as they are | 97.2% | 0 | 0 |
| 50 px face | 97.1% | 0 | 0 |
| 32 px face | 94.5% | 0 | 0 |
| 16 px face | 74.1% | 0 | 0 |
| a little blurred | 78.5% | 1 | 1 |
| blurred | 60.3% | 1 | 3 (0.6%) |
| 50 px face, blurred | 61.0% | 1 | 2 (0.4%) |
| 32 px face, blurred | 60.7% | 1 | 3 (0.6%) |
| very blurred | 24.8% | 13 (2.6%) | 27 (5.5%) |

- **Wrong matches came with a heavy loss of detail, and only when the remembered face had lost it
  too**: a blurred face asked against sharp ones matched nobody wrongly in any row. Size alone, down
  to 16 px, gave none, but shrinking loses less detail than the blur used here, so the two are not
  compared like for like.
- The amount of fine detail in the aligned crop separates them: a limit that kept every sharp face,
  16 px ones included, removed all the mistakes of the "very blurred" row. The limit was chosen on
  the same pictures it was judged on. It is not built: no face in the 80 photographs was under it,
  and only about 1 in 100 in a video came near it, so its use is small against storing one more number for
  every face.

## Other settings that were tried

| Idea | Result | Decision |
|---|---|---|
| Compare with the average of a person's faces, or with both, instead of the closest one | Within about 1 point either way on LFW, CelebA and Commons; no stranger matched with any of them | Keep the closest face |
| The larger recogniser (`glintr100`) | On CelebA 0.3 to 1.6 points more found at 0.45, but the best stranger rises from 0.38 to 0.43; level with each other at equal safety; 1.7 times the time for a face | Keep the present one |
| Call a face small under 24 px, not 50, in Faces to name | 33 of 101 unclear faces would move to the main list, and 76% of them resemble a face in another photograph | Keep 50. A group waits there only when nobody is suggested for it, and the owner asked for small, far faces to be out of the way. Who these faces are was not checked, and bursts of one scene may explain the 76% |

What does help is more named photographs of a person: with 2, 5 and 10 remembered, 88%, 96% and 97%
were found on the checked Commons set, and 93%, 96% and 97% on CelebA.

## Limits

- Only the small and blurred faces have a committed tool. The other figures came from scratch
  scripts on the sets' stored vectors and cannot be repeated from the repository.
- None of the sets holds relatives or children growing up, the hard cases in a family library.
- The blur is artificial. Real blur comes with movement and compression.
- The 80 photographs hold bursts of one scene, and nobody labelled who is in them.

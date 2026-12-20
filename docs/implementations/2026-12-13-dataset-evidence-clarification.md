# Dataset evidence clarification (issue 183)

- **Date:** 2026-12-13
- **Status:** partial; issue #183 remains open as a release blocker
- **Change:** clarify the CelebA evidence without changing the project restrictions

## What and why

The official CelebA page supplies a citation but does not explicitly state citation as a condition
in its agreement. The project retains the owner's recorded citation requirement. The same page says
the images are not MMLAB's property; the record no longer presents the project's particular use as
cleared by the agreement. Individual image rights and clearance for that use remain unverified.
The historical implementation entry and the issue row in the status page point to the clarification.

## Verification and follow-up

- Read the [official CelebA page](https://mmlab.ie.cuhk.edu.hk/projects/CelebA.html), Agreement and
  Citation sections, 2026-12-13. The non-commercial research scope and copying restrictions remain.
- The web tool could not access the live LFW page on 2026-12-13. No new LFW grant was found; the
  archived-page evidence and conservative release gate remain as recorded.
- No dataset, image, biometric data or private result was downloaded or uploaded. No installer was
  inspected; the prior configuration-only audit must be followed by an actual installer inspection
  before release.
- Documentation only; no application behaviour or specification changed.

## Recheck 2026-12-20

- Re-read the official CelebA Agreement and Citation and the LFW technical report. The published
  CelebA restrictions and the distinction between the supplied citation and the project's citation
  requirement remain as recorded. Neither source clears individual image rights for this use.
- The web tool could not access the live LFW page or its archived snapshot. The earlier archived
  reading remains historical; LFW permissions remain unverified and #183 remains an M8 release blocker.
- Updated section 10.3 of the evidence record. No dataset or private material was accessed, and no
  release artifact was inspected. The installer inspection and rights questions remain open.

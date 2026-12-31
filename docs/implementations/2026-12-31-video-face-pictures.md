# Faces found in videos can be seen and named

- **Date:** 2026-12-31
- **Milestone:** M8 (daily use)
- **Status:** built and tested; not yet checked with a real video

Using the app with a video showed four faults: every face was a broken picture, the page said no
faces were found above the faces it found, Faces to name left videos out, and an import said
"Imported 1 image." with nothing about the video waiting for Process.

## What must be true

| | Criterion | Proof |
|---|---|---|
| V1 | A video face shows the frame it was seen in, on every screen | `test_api_sources.py -k video_face`, `test_video_frames.py -k recorded_time`; the real app |
| V2 | No screen loads the video file to draw a face | screen tests of Faces to place, a person's page and Faces to name |
| V3 | Nothing is stored: no copy of a face outlives a forget or a delete | `no-store`, no artifact and no migration; V1's test |
| V4 | A face placed by hand keeps when it was seen, also one placed before this change | `test_corrections.py -k moment`, `test_api_memory.py -k without_its_time` |
| V5 | Video faces are listed and named in Faces to name; two faces of one frame are never one group | `test_api_faces_to_name.py -k video`, `test_lookalike_groups.py -k video` |
| V6 | A long video never pushes the pictures' faces out | `test_api_faces_to_name.py -k long_video` |
| V7 | The app says what happened to an imported video, and never "no faces" above faces | `messages.test.ts`, `UnresolvedFaces.test.tsx` |

## How

- `GET /api/v1/sources/{id}/faces/{observation_id}/crop` decodes the one frame (`frame_at`: the
  sampler at a rate where every frame has its own slot, from the recorded time) and cuts the face
  with the margin camera faces have. Decoding when asked works for videos already processed and
  leaves nothing for forget and delete to clean up. Measured on a made-up clip with a key frame
  every ten seconds: 0.45 to 0.64 s a face at 1080p and 0.7 to 0.9 s at 4K; six at once take 1 s
  and 2 s. A time that no frame has gives no picture, never a neighbour's: 48 recorded times up to
  2 h 47 min into a made-up 23.976 fps clip each gave back their own frame.
- `face_crop` now means "this face has its own picture", for cameras and videos. Two screens read
  it as "this is a camera", so an appearance now carries `source_type`.
- `resolve_representation` records a video face as a moment (`TRACK`, start equal to end), as a
  carried-over decision already was. A face placed earlier has no time of its own; it is read from
  its observation, so nothing is migrated.
- Faces to name takes 4,000 faces, pictures first. Grouping 4,000 video faces of 8 to 400 made-up
  people took 0.4 to 1.1 s.

## Known limits

- A video that is missing or was moved shows no faces until it is found again.
- Naming faces of one appearance records a moment for each, not one span.
- A background person in a film is listed too; ignoring faces is a later task.

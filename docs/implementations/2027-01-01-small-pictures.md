# Small pictures for the screen, and a quicker import

- **Date:** 2027-01-01
- **Milestone:** the owner's daily-use list ([plan](../plans/DAILY_USE_PLAN.md))
- **Status:** built; tested with synthetic data and on copies of 80 of the owner's photographs

## What changed

- The Library and every list of faces loaded whole photographs and let the window shrink them: 48
  photographs are 166 MB. `GET /sources/{id}/preview` now answers an image as a JPEG of at most
  640 pixels on its longer side, and `/sources/{id}/faces/{observation_id}/crop`, which answered
  only faces in videos, also answers faces in images, at most 192 pixels. A photograph opened on
  its own page still loads the original.
- Nothing is stored: each picture is made for the request (`Cache-Control: no-store`), so deleting
  a source or forgetting a person leaves no copy behind. A JPEG is decoded at a fraction of its
  size, never under the size asked for, and a face is cut out before its colours are converted.
- At most four photographs are decoded at once; further requests wait. Each can take a few hundred
  megabytes while it is open.
- Reading a file reserved the largest size an import may have (512 MB) every time, about 125 ms.
  `read_at_most` reads a megabyte at a time.

## Measured

80 photographs from a phone, on copies, backend only:

| | Before | After |
| --- | --- | --- |
| 48 pictures of a Library page | 165.7 MB | 2.9 MB |
| 113 faces of Faces to name | 115.5 MB | 0.9 MB |
| Import of one photograph | 0.32 s | 0.15 s |

The server needs about the same time for a page of small pictures as it needed to send the
originals (0.8 to 1.1 s for 48, 1.4 to 1.6 s for 113 faces). What is saved is the window's work: it
no longer decodes each photograph in full.

## Limits

- `face_crop` in the API is now always present. It was `null` for a face in an image.
- The pictures are made again each time a page is opened.

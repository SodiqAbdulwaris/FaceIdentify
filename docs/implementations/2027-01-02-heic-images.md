# HEIC photographs are accepted

- **Date:** 2027-01-02
- **Status:** done (awaiting review and the owner's merge)
- **Branch:** `feat/heic-images`

## What changed

- `backend/infrastructure/media/heic.py` (new): recognises a HEIC by its `ftyp` brands, reads the primary
  image's stored size from the file's own boxes (`meta` > `pitm`, `iprp` > `ipco` + `ipma`, the `ispe`
  property) without decoding, and decodes by running the pinned FFmpeg on a copy of the bytes in a private
  temporary folder, to an uncompressed BMP on a pipe. The temporary folder is removed when FFmpeg ends. Output
  is capped (four bytes a pixel), FFmpeg has a two-minute limit, one thread, and may open only `file`
  protocols.
- `backend/infrastructure/media/image.py`: HEIC is a sixth format (`image/heic`). `decode_image` takes an
  optional `heic` converter; without one a HEIC is refused as not ours, as before. The size limit is checked
  from the header before FFmpeg starts, and again on the BMP it returns. Orientation is FFmpeg's `irot` and
  `imir` handling, applied once; the EXIF orientation of a HEIC is not applied on top (the HEIF standard
  says the properties are the orientation; libheif does the same).
- The converter is given to every place that decodes: import (`ImportSourceUseCase`), processing
  (`ExecuteProcessingJob`, from its existing `video_tools`), face search (`FaceQuery`), and the preview and
  face-crop routes. A missing FFmpeg is `503 MEDIA_TOOLS_UNAVAILABLE`, not a corrupt picture.
- **Every picture the window shows is a JPEG.** The Library preview and the face crops were already JPEGs
  decoded from the original. `GET /sources/{id}/media` (the full-size view) streamed the original bytes; for a
  HEIC it now answers a full-size upright JPEG (quality 92, made per request, `ETag` `<sha256>-jpeg`). Export
  still copies the original bytes (tested: the exported file equals the imported one). The search picture the
  user chose is shown by its face crops, which the backend makes.
- Desktop: the pickers offer `.heic` and `.heif`; a folder import counts them as photos, no longer as
  "unsupported" (that list is now GIF and TIFF). Face search in the window accepts a HEIC by its name, since
  Windows gives one no type without a HEIF codec.
- Messages: the two `MEDIA_FORMAT_UNSUPPORTED` texts name HEIC.

## Decision: FFmpeg, not `pillow-heif`

| | `pillow-heif` 1.9.0 (Windows wheel) | pinned FFmpeg (already shipped) |
|---|---|---|
| Licence | wheel declared **GPLv2**: bundles `libx265` 4.3 (GPL-2.0), `libheif` and `libde265` (LGPL-3.0), MinGW runtime | LGPL-3.0-or-later build, no `--enable-gpl`, no `libx265` |
| Installer size | about +27 MB (x265 alone is 22.7 MB) | none |
| Project rule | fails D2 "no GPL components" (PyAV was rejected for the same `libx265`); `libheif` links x265, so it cannot be removed | passes |
| Phone files (grid, thumbnail, `irot`, `imir`) | yes | yes, checked against libheif on 30 variants |
| Isolation | in the backend process | its own process |
| Cost | tiny code | a subprocess and a temporary file per HEIC; 0.6 s for a 12 MP photograph (4032 by 3024, one thread, measured here) |

FFmpeg wins on the licence alone. The licensing record is `docs/research/licensing-and-commercialization.md`
section 4.2, including the HEVC patent question, which the owner's lawyer has to answer before anything is
sold or given to others (decoding H.265 is already done for video).

## Things worth knowing

- **Tests.** `tests/unit/test_heic_decode.py` (header, decoding, rotation once, EXIF ignored, part of a
  picture, too-large before FFmpeg starts, a picture larger than its header says, damaged pixels, every cut
  of the header, spoiled headers, temporary folder emptied, FFmpeg that cannot start) and
  `tests/integration/test_api_heic.py` (import, processing, face search by path and by bytes, the JPEG
  views, export bytes, a face crop, damaged and oversized files). They need the pinned FFmpeg like the
  video tests (`FACEIDENTIFY_TEST_FFMPEG_STATE`).
- **Fixtures** are made up: `tests/fixtures/heic/*.heic`, 2 to 4 KB each, made by
  `scripts/make_heic_fixtures.py` (it uses `pillow-heif` to encode tiles in a scratch environment, and writes
  the phone-style container by hand; `pillow-heif` is not a project dependency). They are 100 by 76 pixels,
  because the API tests allow 10,000 pixels and HEVC needs even sizes.
- **Not done:** a HEIC with an alpha or depth auxiliary image uses only the primary picture; HEIF files coded
  with something other than HEVC (for example JPEG in HEIF) are refused as corrupt; a 10-bit HEIC was not tried
  (FFmpeg converts it to 8 bits; its colours were not checked); large previews decode the whole photograph (no smaller
  decode as for a JPEG).
- A first HEIC on a machine whose FFmpeg is not installed asks `media_tools` like a video does, which may
  start the download of the pinned build; the installer ships it.

## Independent review (2027-01-02, a fresh read-only reviewer)

No blocking finding. Fixed after it:

- A crafted file whose `pitm` or `ipma` box ended the file early raised `IndexError`, which reached the
  caller as a 500. The reads are bounds-checked now, with tests for three such files.
- `hevc`, `hevx`, `hevm` and `hevs` name image sequences, which have no primary picture: they are
  "not ours" again (415), not corrupt.
- The temporary folder ignores a cleanup failure (a scanner holding the file) instead of failing a good
  decode; FFmpeg gets `-max_alloc` so a file whose codec headers claim a huge frame cannot make one huge
  allocation; the BMP is no longer copied once more before Pillow reads it.
- Tests added: the FFmpeg-missing answers (503 on import, search, preview and the full-size view) and a
  `304` that does not start FFmpeg.

Left as they are, and why:

- **Speed of lists of HEIC previews.** Each preview or face crop decodes the whole photograph (FFmpeg cannot
  decode smaller), and `media_tools` re-verifies the pinned files by hash on each call (about 0.24 s here,
  shared with video). The window keeps each answer for the visit, so a photograph is decoded once per visit.
  A long Library of HEICs will feel slower than one of JPEGs; a per-library memo of `media_tools` or a small
  preview cache would fix it and is a separate change.
- A timeout (two minutes) is reported as a picture that could not be read, like any failed decode.
- The temporary copy lives in the system temp folder; a hard kill during a decode leaves it there. Using
  the app's own `temp/` area would need the recovery code to learn about it.

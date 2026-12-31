# Ask when a name is already used

Owner report, 2026-12-31: naming a face "A", then naming another face "A" as a new person, stored
two separate people. The app never looked whether the name was used.

Two different people may share a name (identity model 2.3), so the app asks and never decides.

## What must be true

| | Done when | Proof |
|---|---|---|
| N1 | Naming faces, naming a person or renaming one with a name in use saves nothing and says who has it. Case and outer spaces do not matter | API tests |
| N2 | The check covers the whole library, not only the people a screen has loaded | It is in the backend use case; API test |
| N3 | "Yes, this is A" gives the faces to A: one A afterwards | API and screen tests, the real app |
| N4 | "No, a different person" still makes a second A | API and screen tests |
| N5 | An A known by name only (every face forgotten) gets faces again, not a second A | API and screen tests |
| N6 | Merging one A into the other leaves one A everywhere, with no leftover under "Known by name only" | API test, the real app |
| N7 | Changing only the case or spacing of someone's own name does not ask | API test |

## How it works

- `name_identity` and `rename_person` raise `NameInUseError` unless told `allow_same_name`. The
  routes answer `409 PERSON_NAME_IN_USE` with `details.people`: a person id and one of their
  identities each (`null` when no face is remembered). The error carries ids, never names.
- `POST /faces-to-name/name` also takes `person_id`, for someone known by name only.
- The screens show each person found, with their face, and offer "Yes", "No, a different person" and
  "Cancel". On a person's own page "Yes" is the existing merge.
- A merge that leaves the losing Person with no identity now recycles that Person (state
  `RECYCLED`; the row and its history stay). The merge screen already said that name goes, but it
  stayed on the People page as someone without a face. The `IDENTITY_MERGED` evidence records it as
  `recycled_person_id`.

## Not done

- People already stored twice are not joined automatically: "This is the same person as…" does it.
- Names that only look alike ("Tunde" and "Tunde A.") are not matched.

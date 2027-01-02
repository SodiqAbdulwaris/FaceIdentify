# How the app looks

Chosen by the owner on 2027-01-02 from three sketches: "One question at a time".

- **For:** one person, at a desk, working through many photos of people they know.
- **The idea:** a solid teal panel always says where you are and how much is left. Beside it is the
  one thing to do next.
- **Panel** (`Panel` in `frontend/src/app/Panel.tsx`): the menu, one big number or the page's title,
  and the page's main buttons. Text on it is white. It is the only large coloured area.
- **Two colours:** neutral greys with a little teal in them, and teal `#0c5a66`. Teal means "press
  this" or "you are here". Red, amber and green are only for a real status, always with words.
- **Names, not codes:** colours are set once in `frontend/src/index.css`. Screens use the names.
- **Letters:** the Windows font, Segoe UI Variable. Character comes from size: the number is huge,
  a title is 34px, text is 16px, nothing is under 12px.
- **Corners:** 10px on buttons, fields and photos, 14px on boxes. No pills and no round buttons.
- **Pictures:** the person's own photos, large, with nothing drawn over them.
- **One filled button** in a view.

Rules a new screen keeps: a suggestion is never shown as a fact, a score is never called a
probability, permanent actions stay apart and are confirmed, everything works by keyboard, text has
a contrast of at least 4.5:1, and nothing relies on colour alone.

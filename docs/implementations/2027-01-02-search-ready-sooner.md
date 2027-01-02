# The first face search does not wait for the model

- **Date:** 2027-01-02
- **Status:** built; tested, and timed with the real models on a scratch library

Opening **Search** now gets recognition ready: the worker starts, both models load and the index
opens (`POST /search/face/warm`, `FaceQuery.warm`). Before, the first search did that itself. The
owner chose Search, not the start of the app, so that the graphics card is not used for nothing.

| | Before | After |
|---|---|---|
| First search after opening the app | 5.6 and 6.1 s | 0.30 and 0.34 s |
| Getting ready, while a picture is looked for | | 6.2 s |

A picture given before it is ready waits for the rest of it, as before. It runs the models once on an
empty picture, so nobody's picture is read and nothing is kept. When something cannot be started the
answer is the same `204`, and the search itself says what is wrong.

It happens once for as long as the app is open. A worker that fails may only be started again so
often, and those tries are kept for what a person asks for.

Closing the app in the seconds after Search is first opened waits for the models to finish loading,
as it does for a first search.

Not covered: the camera's search starts on its own page and is not changed.

# Meadas

Browser tool for vehicle measurements and bus logs. `backend` is FastAPI, `frontend` is React. See `README.md`, **Develop**, for how to run and test it.

## The documentation is part of every feature

Whoever adds, changes or removes something that users see or can do updates these in the same pull request:

1. `docs/manual/manual.md`: the user manual, in simple English, step by step. Words on the screen are **bold** and exactly as in the interface.
2. `docs/manual/scenes.mjs`: the picture of the feature, taken by a script. Never add screenshots by hand there, and never show real data.
3. `docs/manual/presentation.md`: only when it is worth showing to others.
4. `README.md`: the details, limits and settings.
5. `frontend/src/features/guide/topics.ts`: the guide in the tool, when one of its tasks has changed.

Then run `npm run build` in `docs/manual`, and `npm run web -- <changed pictures>` for the manual inside the tool, and look at the pictures and pages that have changed. `docs/manual/README.md` says how.

CI fails when `frontend/src` or `backend/app` have changed but the manual has not. Only when users cannot notice the change, write a line `Docs: not needed, <reason>` into the commit message.

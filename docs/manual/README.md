# The manual

One command makes all documents from the texts here, with new pictures of the tool as it is now:

| Document | For |
|---|---|
| `build/Meadas-manual.pdf` | Users: to read, print and copy from |
| `build/Meadas-manual.docx` | Docupedia (Confluence): the same text and pictures |
| `build/Meadas-presentation.pdf` | Showing the tool to others |
| **Manual** in the tool | Users: the same text with a search. It is built with the web pages, from `manual.md` and `pictures/` |

```bash
cd frontend && npm install && cd ../docs/manual
npm install && npx playwright install chromium
npm run build        # about 5 minutes. PYTHON=<path> if backend/.venv is not the Python of the backend
```

It also needs the backend as described under **Develop** in the main README, and [pandoc](https://pandoc.org/installing.html).
The ports 5173, 8000, 8025 and 8765 to 8767 must be free. Nothing real is used: the script starts the tool with sample recordings,
invented people, and stand-ins for the login, the AI, Jira and the mail server. Its answers in the pictures are fixed, and written in `ai.mjs`.

With the variable `TOOL_AUTHOR`, the first page of the manual says who made the tool: `TOOL_AUTHOR='Alex Example; Sam Example' npm run documents`.
On GitHub, set it under **Settings**, **Secrets and variables**, **Actions**, **Variables**. The pictures always have an invented name.

GitHub builds the documents for each pull request and for `main`. Download them there: **Actions**, **Manual**, choose a
run, **Artifacts**.

## Change it together with a feature

1. **Text:** `manual.md`.
2. **Pictures:** each has a scene in `scenes.mjs`, which brings the tool into the state to show. Take only some of them with
   `npm run pictures -- probes trace`, then look at them in `build/pictures`.
3. **Pictures in the tool:** `npm run web -- probes trace` makes small files of the same pictures in `pictures/`. Commit them:
   the server that builds the web pages cannot take pictures itself. Name only those that have changed, so that the project
   does not grow without need. The tests of `frontend` fail when one is missing.
4. **Documents:** `npm run documents`. It fails when a picture or the target of a link is missing, or a picture is in no document.

`npm run template` makes the Word file of **Download template** in the knowledge from `knowledge-template.md`. Run it and commit the file when the fields of a
case or a rule have changed.

The page in the tool reads `manual.md` with a few rules of its own (`frontend/src/features/manual/manual.ts`): headings with an
`{#id}`, texts, lists, tables, pictures, `::: note`, `::: tip`, and questions with answers. Its tests fail on anything else.

A pull request that changes `frontend/src` or `backend/app` but not the manual fails in **Manual is up to date**. When users
do not notice the change, say why in a commit message or in the description of the pull request:

```
Docs: not needed, only faster
```

To make this binding, a repository administrator marks the check as required under **Settings**, **Branches**.

## Import into Docupedia

1. Create an empty page.
2. Open **⋯** at the top right, then **Import Word Document**, and choose `Meadas-manual.docx`.
3. Choose to split the document by **Heading 1**, so that each chapter becomes a page of its own.

For a new version, import it over the same page and choose to replace it. The names of the menus can differ between versions of
Confluence, and an administrator can have switched the import off. The PDF can be attached to any page.

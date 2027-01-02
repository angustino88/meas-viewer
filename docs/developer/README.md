# Meadas for developers

For people who change, run or check Meadas: how it is built, where things are, and how to add something. It is the place to start. [Settings](#settings) has every line of `.env`. Every limit is in the
[README](../../README.md), and how to use the tool in the [manual](../manual/manual.md). The code is on [GitHub](https://github.com/angustino88/meas-viewer).

Contents: [In short](#in-short) · [Start on your PC](#start-on-your-pc) · [The programs](#the-programs) · [A recording](#how-a-recording-goes-through-meadas) · [A request](#how-a-request-is-answered) ·
[The code](#where-things-are-in-the-code) · [The data](#what-is-stored-where) · [Add something](#add-something) · [Tests](#test-and-send-a-change) · [Run it](#run-it-for-others) · [Settings](#settings) · [Security](#security) · [Read more](#read-more)

## In short

Meadas is a web tool for recordings of vehicles. People upload files of up to 10 GB, and look at signals and bus messages in the browser. Four ideas explain most of the code:

1. **The database knows what there is, and files hold the samples.** PostgreSQL has the recordings, signals, rights and jobs. Samples and frames are in Parquet files.
2. **Long work is a job.** The API answers at once, and a worker does the work. The browser asks again until the result is there.
3. **A chart shows fewer points, but every number is exact.** Charts get the lows and highs. Probes, statistics, searches and exports always read the original samples.
4. **The server checks the access for every request.** The browser only hides what somebody cannot do.

![The technology of Meadas](../design/pictures/technology.png)

| Part | Made with |
|---|---|
| Page in the browser | React, TypeScript, Vite. uPlot draws the curves, three.js the vehicle |
| API | Python, FastAPI, SQLAlchemy, Pydantic |
| Work in the background | Celery, with Redis between the API and the workers |
| Samples and frames | Parquet files, read with DuckDB and PyArrow, calculated with NumPy |
| BLF and ASC files | Rust, in `backend/native`. Python does the same where it is not installed |
| Database | PostgreSQL with pgvector. SQLite on the PC of a developer |
| Sign-in | Microsoft Entra ID |

## Start on your PC

You need Python 3.14 or newer and Node 22. You do not need Docker, PostgreSQL, Redis or a Microsoft account.

**First terminal, the API:**

```bash
cd backend
python -m venv .venv && . .venv/bin/activate
pip install -r requirements.lock -e '.[dev]'
python install_models.py        # local multilingual search, also run by the Docker build
pip install ./native            # optional, needs Rust 1.88 or newer: BLF and ASC files are read and written, and invalid values are found, much faster
mkdir -p data && alembic upgrade head
python -m tests.fake_entra &    # stands in for Microsoft, so no app registration is needed
export AAD_AUTHORITY=http://localhost:8765 AAD_CLIENT_ID=dev-client COOKIE_SECURE=false
export ADMINS='["ann@example.com"]'
export AAD_TENANT_ID=00000000-0000-0000-0000-000000000001
uvicorn app.main:app --reload --reload-dir app    # http://localhost:8000/api/docs, after the sign-in
```

**Second terminal, the page:**

```bash
cd frontend
npm install
npm run dev                                        # http://localhost:5173
```

Then open http://localhost:5173 and sign in as Ann, who is an administrator. Bob and Carla begin without a team. The workspace **Examples** fills itself with recordings in about a minute.

| | On your PC | On a server |
|---|---|---|
| Database | SQLite, one file in `backend/data` | PostgreSQL |
| Jobs | Run inside the API (`JOB_BACKEND=thread`) | Run in the workers, with Redis |
| Assistant and search models | Run inside the API | Have containers of their own |
| Sign-in | Everybody can sign in as anybody | Microsoft Entra ID |

- **More test files:** `python -m app.samples ../samples` in `backend` writes recordings of every kind, with faults in them to find.
- **When you save a Python file, the API starts again.** A job that was running then stops, and is only repeated after 5 minutes.
- **With an AI, Jira or e-mail:** see [AI suggestions](../../README.md#ai-suggestions), [Jira tickets](../../README.md#jira-tickets) and [Notifications and e-mail](../../README.md#notifications-and-e-mail). `backend/tests` has stand-ins for all of them.

## The programs

Docker Compose starts these containers. `backend`, the workers, `beat`, `assistant`, `models` and `migrate` are the same image with another command.

| Container | What it does | Memory, at most |
|---|---|---|
| `web` | Nginx: gives out the page, and passes `/api` on to the API. HTTPS ends here | |
| `backend` | The API, in 4 processes | 24 GB |
| `worker-heavy` | Long jobs: read new files, unpack ZIP files, convert MF4 and videos. Automatic checks when nothing else waits | 16 GB |
| `worker-light` | Short jobs: decode messages, computed signals, bus health, cleanup | 6 GB |
| `beat` | The clock. It starts what is due each minute or hour. There may only be one | 512 MB |
| `assistant` | Two containers that work on the questions to the AI Assistant | 2.5 GB each |
| `models` | The two models of the search in the knowledge | 2 GB |
| `postgres` | The database | 2 GB |
| `redis` | Which jobs wait. It only has their IDs | 1 GB |
| `migrate` | Changes the tables after an update, then ends. The others wait for it | |
| `copilot`, `backup`, `restore` | Only when they are switched on | |

When `assistant`, `models` or `beat` is away, people can still open recordings. `docker-compose.dev.yml` has all of them.

## How a recording goes through Meadas

![How a recording goes through Meadas](pictures/recording.png)

**An API request never opens an original file.** When a signal has no samples yet, the API adds a job and answers 202. `backend/app/services/conversion.py` decides which jobs are needed.

| Job | Queue | What it does | Code |
|---|---|---|---|
| `ingest` | heavy | Reads a new file: its list of signals, and all frames of buses | `backend/app/processing/ingest.py` |
| `unpack` | heavy | Takes the recordings out of a ZIP file | `backend/app/services/archives.py` |
| `video` | heavy | Makes an MP4 file that every browser can play | `backend/app/services/videos.py` |
| `change` | heavy | Writes a new CAN log with changes | `backend/app/services/changes.py` |
| `convert` | heavy | Samples of an MF4 or ByteSoup file | `backend/app/processing/series.py` |
| `decode` | light | Samples of a CAN message, with a DBC or ARXML file | `backend/app/processing/series.py` |
| `compute` | light | A computed signal, from its formula | `backend/app/processing/compute.py` |
| `uds` | light | Signals from diagnostic messages | `backend/app/services/uds_signals.py` |
| `bus` | light | Bus health | `backend/app/services/bus_health.py` |
| `diagnostics` | light | Diagnostic messages and trouble codes | `backend/app/services/diagnostics.py` |
| `check` | checks | The automatic checks of a new recording | `backend/app/services/auto_checks.py` |
| `delete` | light | Deletes a recording and its files | `backend/app/workers/runner.py` |

**No job is lost.** The table `jobs` is the truth, and Redis only carries IDs (`backend/app/services/jobs.py`):

- A worker takes a job with one update of its row. So two workers never do the same job, also when a message arrives twice.
- While it works, it writes a sign of life every 20 seconds. When this stops for 5 minutes, the job goes to another worker. After 3 attempts, it has failed.
- A job that is stopped can leave half a file. So every result is written to `tmp` first, and only moved into place when it is complete.

## How a request is answered

1. **Nginx** passes everything below `/api` on. It limits how often somebody can try to sign in.
2. **`backend/app/main.py`** asks for a signed-in person, for every router at once. So a new endpoint cannot be public by accident. Changes from other websites are refused.
3. **The endpoint** in `backend/app/api/v1` checks the access first, with a helper of `backend/app/api/deps.py`.
4. **A service** in `backend/app/services` has the rules. It does not use FastAPI, and raises a `ServiceError` with a status and a sentence for people.
5. **The answer** is a class in `backend/app/api/schemas.py`. An error is `{"detail": "a sentence"}`, and the page shows this sentence. Only 422 has a list of the wrong fields.

| Status | What it means here |
|---|---|
| 202 | Not ready yet. Ask again in a moment |
| 400, 422 | The request makes no sense, or a field is wrong |
| 401 | Not signed in |
| 403 | You can see it, but you may not do this |
| 404 | It does not exist, **or it is not yours**. Both have the same answer, so nobody can find out what others have |
| 409 | Not possible in this state, such as a recording that is not ready |
| 413, 507 | Over the limit of the person, or the disk is full |
| 503 | Busy, or not ready. Try again in a moment |

**All endpoints with their fields** are at `/api/docs` on your own PC, and for programs at `/api/openapi.json`. Both need a sign-in. An endpoint needs the cookie of a person who has signed in: there are no keys for other programs yet.

**Many people at once:** an endpoint that reads many samples is marked with `@shared` (`backend/app/api/reads.py`). The same question of several people is then only answered once, and long ones wait until there
is enough memory.

## Where things are in the code

Nearly every module begins with a sentence that says what it is for. In the backend (`backend/app`):

| Folder | What is in it |
|---|---|
| `backend/app/api` | Endpoints, one file for each subject, and the forms of requests and answers |
| `backend/app/services` | The rules: uploads, jobs, rights, workspaces, databases, checks, cleanup |
| `backend/app/parsers` | Reads MF4, BLF, ASC, ByteSoup, ZIP files and videos |
| `backend/app/decoders` | DBC and ARXML files, diagnostics, and how bytes become values |
| `backend/app/processing` | Calculates: conversion, formulas, bus health, spectra |
| `backend/app/query` | Reads Parquet: charts, probes, statistics, event search, trace, export |
| `backend/app/storage` | The only place that knows where files are |
| `backend/app/domain` | The tables, and the numbers of channels and IDs on all buses |
| `backend/app/knowledge` | The knowledge of a team: search, skills, solved cases |
| `backend/app/agent` | The AI Assistant: its steps, its tools, its report |
| `backend/app/llm` | Asks the AI, with its tokens and limits |
| `backend/app/workers` | Celery, and the code that runs a job |
| `backend/app/core` | Settings, database connections, certificates, the number of each request, numbers for a monitoring system |
| `backend/native` | The part in Rust |

**Some parts may not use others.** `backend/tests/test_borders.py` checks it:

- `parsers`, `decoders`, `processing`, `query` and `storage` calculate and store. They know nothing of people, rights, requests or the AI.
- Only the API uses `agent`. Nothing in `services` may import it.
- `agent` only sees three modules of the knowledge: `library.py`, `contract.py` and `skill_texts.py` in `backend/app/knowledge`.

In the frontend (`frontend/src`):

| Folder | What is in it |
|---|---|
| `frontend/src/api` | `client.ts` has one function for each endpoint, and `types.ts` the forms of the answers |
| `frontend/src/features` | One folder for each subject: `graph`, `trace`, `analysis`, `files`, `databases`, `assistant` and others |
| `frontend/src/features/workspace` | The page with an open recording. `store.ts` has the lanes, signals, probes and the zoom |
| `frontend/src/shared` | Buttons, icons, formats and search that all features use |
| `frontend/src/styles.css` | All colors. The top of the file says what each color means |

- **Data of the server** is in React Query. **What somebody has chosen**, and other parts of the page need too, is in small Zustand stores. Only what one component needs stays in it.
- **Calculations are in `.ts` files, and pictures in `.tsx` files.** So each calculation has a test next to it, without a browser.
- **Times are whole nanoseconds** everywhere, also in the browser.

## What is stored where

PostgreSQL never has samples or frames. The tables are in `backend/app/domain/models.py`:

| Group | Tables |
|---|---|
| People and rights | `users`, `user_sessions`, `workspaces`, `workspace_members`, `access_requests`, `teams`, `team_members`, `team_proxies`, `team_requests`, `team_changes`, `role_changes` |
| Recordings | `measurements`, `folders`, `videos`, `upload_chunks`, `bookmarks`, `displays`, `recording_views` |
| Signals and frames | `channel_groups`, `signals`, `frame_id_summary` |
| Work | `jobs`, `checks`, `check_results`, `saved_searches` |
| DBC, ARXML and names | `bus_databases`, `database_attachments`, `names_files`, `kept_comparisons` |
| Working together | `live_sessions`, `live_people`, `notifications`, `feedback` |
| Assistant and knowledge | `analyses`, `kept_analyses`, `knowledge`, `knowledge_parts`, `code_versions`, and those that begin with `hub_` |
| Report | `usage_days`, `file_times`, `people_days`, `ai_usage_days` |
| State of the server | `server_signs`, `server_problems` |

A **measurement** is a recording. It has **channel groups**, and each group has **signals** with the same times. A group is one table in an MF4 file, one CAN message, or one computed signal. The samples of
a group are in one or a few Parquet files, each with the column `t_ns` for the time.

**Read and write samples only with `backend/app/storage/series_file.py`**, not with PyArrow or DuckDB directly. Most signals were recorded as whole numbers with a factor, such as 2215 for 22.15 °C, and the file
has these whole numbers, because they are much smaller. Who reads it directly gets numbers without their factor, so `tests/test_borders.py` has a list of those that open Parquet files themselves. The module gives the values
back exactly, and writes a column as it is when one of its samples would not come back to the last bit. For DuckDB, `series_file.sql` gives the expression of a column.
The [design](../design/measurement-files.md) says how the samples are packed, what was measured, and why Meadas has no file format of its own.

The data folder (`DATA_DIR`). `backend/app/storage/local.py` makes all of these paths:

| Folder | What is in it | Can it be made again? |
|---|---|---|
| `originals/<id>` | The file as it was uploaded | **No** |
| `processed/<id>` | `frames.parquet` of a bus log, samples of the signals, the video | From the original, not the video |
| `databases`, `knowledge`, `code`, `feedback` | Files that people have added | **No** |
| `uploads-tmp` | Uploads that are not complete | |
| `tmp`, `unpacked` | For the work, and for fast charts | Yes |

## Add something

Each of these has an example in the code that is small and complete. Copy the way it is done there.

### An endpoint

Example: `backend/app/api/v1/bookmarks.py`, with its test `backend/tests/test_bookmarks.py`.

1. Write the forms of the request and the answer in `backend/app/api/schemas.py`.
2. Write the endpoint, as below. Get the recording with a helper, because it checks the access.
3. A new file also needs its name in the list in `backend/app/main.py`.
4. Add a function to `frontend/src/api/client.ts`, and the type to `frontend/src/api/types.ts`.
5. Test what happens without access: 404 for strangers, and 403 for who can only view.

```python
@router.get("")
def list_bookmarks(measurement_id: str, s: Db, user: CurrentUser) -> list[BookmarkOut]:
    ready_measurement(s, measurement_id, user)
    rows = s.scalars(select(Bookmark).where(Bookmark.measurement_id == measurement_id))
    return [_out(b) for b in rows]
```

| Helper in `deps.py` | For |
|---|---|
| `find_measurement` | Somebody who may open it |
| `ready_measurement` | The same, and it is ready to read |
| `editable_measurement` | Somebody who may change it |
| `OpenWorkspace`, `EditWorkspace` | The same for a workspace |
| `needs(feature)`, `Admin` | What only some [roles](../../README.md#roles) can do |

### A table or a column

1. Change `backend/app/domain/models.py`.
2. Let Alembic write the migration, with the commands below. `0002` is the next number here.
3. Read the new file in `backend/migrations/versions`, and correct it. A new column without NULL needs a value for the rows that are there: give it a `server_default`.
4. Run `alembic upgrade head`, `alembic check` and `pytest tests/test_migrations.py`.

```bash
alembic upgrade head
alembic revision --autogenerate --rev-id 0002 -m "what it is for"
```

Another branch can have the same number. Git sees no conflict there, but the test does.

### A kind of job

1. Choose a name of up to 12 letters, and write a function that does the work. It gets `report`: call it often. It shows the progress, and stops the job when the recording was deleted.
2. Call the function in `_run` in `backend/app/workers/runner.py`.
3. Add the name to `HEAVY` in `backend/app/services/jobs.py` when it needs much time or memory.
4. Start it with `jobs.add_job`, then commit, then `jobs.dispatch`. Before the commit, the worker would not find it.
5. Write the function so that it can run twice: a job is repeated when its worker has stopped.

### A file format

Example: `backend/app/parsers/bytesoup.py`.

1. Write a reader in `backend/app/parsers`. It gives the list of signals, and the samples of a group.
2. Use it in `backend/app/processing/ingest.py` for the list, and in `convert_group` in `backend/app/processing/series.py` for the samples.
3. Add the extension, and how the file begins, to `backend/app/services/uploads.py`.
4. Add an invented file to `backend/app/samples.py`, so that there is something to test with.

A log with frames is another case: see `backend/app/parsers/can_log.py`. It gives the columns of `FRAME_SCHEMA`, and the trace, decoding and bus health then work without a change.

### A panel in the workspace

Example: `frontend/src/features/analysis/BookmarksPanel.tsx` with `frontend/src/features/analysis/bookmarks.ts`.

1. Add its name to `BottomPanel` in `frontend/src/features/workspace/shortcuts.ts`.
2. Add a tab to `TABS`, and the panel itself, in `frontend/src/features/workspace/WorkspacePage.tsx`.
3. Add it to `PANELS` in `frontend/src/features/workspace/panels.ts`. Then a saved display can open it.
4. Use the colors of `frontend/src/styles.css`, and no new ones. `frontend/src/colors.test.ts` measures how well they can be read.

### A tool of the AI Assistant

Example: `STATISTICS` in `backend/app/agent/tools/signals.py`.

1. Write a function that calculates something and returns it as text. It may not contain lists of samples, frames or names of files.
2. Describe it in a `Tool`: its name, its title for people, and what the AI is told about it.
3. Add it to `EVERY` in `backend/app/agent/tools/__init__.py`.
4. Test it without an AI. `backend/tests/fake_ai.py` stands in for one.

The name stays forever, because it is in the answers that people have kept. The [design of the assistant](../design/ai-assistant.md) says why it works like this.

### A setting

1. Add it to `backend/app/core/config.py`, with a value that is right for most.
2. Pass it on in `docker-compose.dev.yml`. Without this, a container does not see it.
3. Describe it in `.env.example`, and in [Settings](#settings) with how to choose its value. The check **Manual is up to date** fails without it.

## Test and send a change

| Command | In | What it checks |
|---|---|---|
| `pytest tests/test_bookmarks.py` | `backend` | One subject, in seconds |
| `pytest` | `backend` | Everything, with SQLite. It takes about 10 minutes |
| `ruff check . && ruff format .` | `backend` | The style of the code |
| `npm test` | `frontend` | All calculations of the page |
| `npx tsc --noEmit` | `frontend` | The types |
| `cargo clippy` | `backend/native` | The part in Rust |

The tests never use real data. They have invented recordings (`backend/app/samples.py`), and stand-ins for Microsoft, the AI, Jira and the mail server. They use a database of their own, and delete all tables in it.

**The manual belongs to every change that people can see.** The same pull request changes the text and the picture, see [CLAUDE.md](../../CLAUDE.md) and [the manual](../manual/README.md). When nobody can notice the change, write
`Docs: not needed, <reason>` into the commit message.

GitHub checks every pull request:

| Check | What it does |
|---|---|
| backend | Style, all tests with SQLite and again with PostgreSQL, the migrations, and the causes that the assistant finds |
| frontend | Tests, types and the build |
| images | Starts all containers, tries whether they ask for the sign-in, waits until the examples are read, and starts again with HTTPS |
| Manual is up to date | The manual has changed with the tool, this page only names files and tables that exist, and it has every setting with the right value |
| documents | Takes all pictures of the manual again. So it also finds a feature that does not work any more |

## Run it for others

```bash
cp .env.example .env      # set POSTGRES_PASSWORD, AAD_TENANT_ID and AAD_CLIENT_ID
docker compose up --build -d
```

| Question | Answer |
|---|---|
| Which settings are there? | [Settings](#settings) has all of them, and how to choose each value |
| Does it run? | **State of the server** in **Administration** says it for each part, see [Monitoring](../../README.md#monitoring). On the server: `docker compose ps`. `/api/health` says that the API runs, and `/api/ready` that it also has its database and its files |
| HTTPS, domain, proxy | [Login and HTTPS](../../README.md#login-and-https) |
| Backup | [Backup](../../README.md#backup). The database and the data folder belong together |
| How many people can use it? | [Load test](../../README.md#load-test) |
| More than one PC | [The design](../design/load-balancer.md). Meadas is prepared for it, and the load balancer is not built yet |

![Meadas on several PCs, as proposed](../design/pictures/load-balancer.png)

When something does not work:

| What people see | Where to look |
|---|---|
| A message with a number | `docker compose logs web backend`, and search for the number |
| The page shows 502 | `docker compose ps`, then `docker compose logs backend` |
| Nothing starts after an update | `docker compose logs migrate` says why, and what to do |
| A new recording waits and waits | `docker compose logs worker-heavy`, and the jobs below |
| A signal does not appear | `docker compose logs worker-light`, and the jobs below |
| The assistant does not go on | `docker compose logs assistant` |
| The search in the knowledge only finds exact words | `docker compose logs models` |

Which jobs are there, and what went wrong:

```bash
docker compose exec postgres psql -U meas -c "select kind, state, count(*) from jobs group by 1, 2 order by 1, 2"
docker compose exec postgres psql -U meas -c "select kind, error, finished_at from jobs where state = 'FAILED' order by finished_at desc limit 10"
```

## Settings

All settings are in the file `.env`, next to `docker-compose.dev.yml`. Most people only need the [first four](#what-you-have-to-set) and [those for their PC](#memory-and-cpu). Everything else can stay as it is.

### Change a setting

1. Write it into `.env`, as `NAME=value`, without spaces around the `=`.
2. Run `docker compose up -d`. It starts only those containers again whose settings have changed. Do it when few people work.
3. When something does not start, `docker compose logs backend` says which setting is wrong.

- **Empty or missing:** the setting has the value under **If not set**.
- **Text with a `$`, or with a space and a `#`:** put it between single quotes, such as `'my$text'`. Otherwise a part of it is lost.
- **Lists** have brackets and double quotes, and are on one line: `["a.example.com", "b.example.com"]`.
- **Bytes** are written in full: `50000000000` is 50 GB. **Memory** has a short form: `24g` or `2500m`.
- **Keep a copy of `.env` in a safe place.** It has passwords, it is not in the backup, and Git ignores it. Never send it to anybody.

### What you have to set

Without the first three, Meadas does not start.

| Setting | What it is | If not set | How to choose |
|---|---|---|---|
| `POSTGRES_PASSWORD` | Password of the database. No person has to type it | Required | Make one with `openssl rand -hex 24`. Use only letters and digits, because an `@` or a `%` breaks the address of the database. Choose it before the first start: the database keeps its first password |
| `AAD_TENANT_ID` | Your organization at Microsoft | Required | **Directory (tenant) ID** of the [app registration](../../README.md#login-and-https) |
| `AAD_CLIENT_ID` | Meadas at Microsoft | Required | **Application (client) ID** on the same page |
| `ADMINS` | The first administrators | `[]` | Yourself and one more person, such as `["ann@example.com", "bob@example.com"]`. They make others administrators in the tool. These here cannot lose the role there |
| `AAD_ALLOWED_DOMAINS` | Only these domains can sign in | `[]` | Keep `[]` when everybody of your organization may sign in. Else for example `["example.com"]` |

### Memory and CPU

First look at your PC. `free -h` shows the memory under **total**, and `nproc` shows the CPUs.

| Your PC | `API_PROCESSES` | `BACKEND_MEMORY` | `ASSISTANT_CONTAINERS` |
|---|---|---|---|
| 48 GB | `2` | `12g` | `2` |
| 64 GB | `4` | `24g` | `2` |
| More than 64 GB | `4` | `24g` | `2`, or `3` when questions often wait |

**`MODELS_AT_ONCE`** depends on the CPUs: leave it empty with up to 19, and write `4` with 20 or more.

Nobody has measured a PC with less than 48 GB. Begin there with one process, `6g` and one container. The [load test](../../README.md#load-test) says how many people your PC can take, and `docker stats` shows what each container uses now.

| Setting | What it is | If not set | How to choose |
|---|---|---|---|
| `API_PROCESSES` | Programs that answer the browsers | `4` | 6 GB of memory for each, and not more than half of the real CPU cores. With more than 4, also change `POSTGRES_CONNECTIONS` |
| `BACKEND_MEMORY` | Most memory of all these processes together | `24g` | `API_PROCESSES` × 6 GB. The limits of all containers together should be a few GB less than your PC has: they are 57 GB with the values of this page |
| `SAMPLE_CACHE_BYTES` | Space on the disk for unpacked samples, so that graphs are faster | `8000000000` | 8 GB are about 30 hours of 16 signals with 1,000 Hz. More when many people look at long recordings, and the disk has space. `0` switches it off |
| `MODELS_AT_ONCE` | Searches in the knowledge that are put in a better order at the same time. Each needs 2 CPUs | Empty | Empty is a quarter of the CPUs. Never more than `4`: the container can take 2 GB. While documents were added, 4 needed 1.9 GB, 5 needed 2.0 GB, and 10 needed 2.5 GB. Less, such as `2`, when graphs get slow while many people search. Who would wait too long still gets a result, in a simpler order |
| `ASSISTANT_CONTAINERS` | Programs that only work on questions to the assistant, so that graphs stay fast | `2` | `0` when there is no AI, or when everybody uses a personal token: they only work on questions with the **Team token** or the **Meadas token**. Each one more needs 2.5 GB |
| `AI_BACKGROUND` | Questions that each of these containers works on at once, `8` at most | `4` | Containers × this number is how many questions go on at the same time, so 8. When questions wait, first set this to `8`, and only then add a container. Your AI has to allow so many at once. `0`: a question stops when its browser is closed |
| `ASSISTANT_MEMORY` | Most memory of each of these containers | `2500m` | Keep it. Take more when `docker stats` shows that it is always full |
| `POSTGRES_CONNECTIONS` | Connections to the database | `200` | 40 for each of `API_PROCESSES`, and 40 for all others. So `200` for 4, and `280` for 6 |
| `POSTGRES_MEMORY` | Most memory of the database | `2g` | `2g` for 200 connections, `4g` for 600 |
| `COPILOT_MEMORY` | Most memory of GitHub Copilot, if it is switched on | `4g` | Keep it. Each question needs about 120 MB, and it works on 24 at once |

### Address and HTTPS

| Setting | What it is | If not set | How to choose |
|---|---|---|---|
| `COMPOSE_FILE` | With or without HTTPS | Required | `docker-compose.dev.yml`, as in `.env.example`, to try it on one PC. `docker-compose.prod.yml` for a team: it has HTTPS |
| `BIND_ADDRESS` | Who can reach Meadas | `127.0.0.1` | `127.0.0.1`: only this PC. `0.0.0.0`: everybody in the network, only together with HTTPS |
| `PORT` | The port without HTTPS | `8080` | Another one when a program already uses it. Then also change the redirect URI at Microsoft |
| `CERTS_PATH` | Folder with the certificate and its key | Empty | Needed with HTTPS, for example `/srv/meas-viewer-certs` |
| `CERT_FILE` | Name of the certificate in this folder | `server.crt` | The name that your file has |
| `CERT_KEY_FILE` | Name of its key | `server.key` | The name that your file has. The key cannot have a password |
| `SERVER_NAME` | The domain name | Empty | Only the name, such as `meadas.example.com`. Other names then lead to it. Empty: Meadas answers to every name |
| `NGINX_HTTPS_PORT` | The port with HTTPS | `443` | Keep it. Another port is a part of the address that people type |
| `NGINX_HTTP_PORT` | Leads to HTTPS | `80` | Another one only when a program already uses it |
| `PUBLIC_URL` | The address for links in e-mails | Empty | Needed with e-mails: what people type, such as `https://meadas.example.com` |
| `TOOL_AUTHOR` | "Developed by …" on the start page | Empty | Names with `;` between them. Everybody can read them, also without signing in |

### Behind a proxy

Leave all three empty when your server reaches the internet by itself. See [Proxy](../../README.md#proxy).

| Setting | What it is | If not set | How to choose |
|---|---|---|---|
| `BACKEND_HTTPS_PROXY` | The proxy on the way to Microsoft, the AI and GitHub | Empty | Ask your IT department, for example `http://proxy.example.com:8080` |
| `BACKEND_NO_PROXY` | What is reached without it | Empty | Servers in your own network, with commas: `ai.example.com,.corp.example.com`. `*.example.com` does not work |
| `ROOT_CA_FILE` | A certificate of your company that the server also trusts | Empty | Only when the log says `CERTIFICATE_VERIFY_FAILED`. Put the file into `certs`, and write `./certs/root-ca.crt` |

### People and their storage

Everybody has **My workspace**, and teams have all others, see [Teams](../../README.md#teams).

| Setting | What it is | If not set | How to choose |
|---|---|---|---|
| `PERSON_QUOTA_BYTES` | Storage of each person in **My workspace** | `5000000000` | 5 GB: enough to try it. At least as much as one usual recording |
| `TEAM_QUOTA_BYTES` | Storage of a new team, for all its workspaces together | `200000000000` | 200 GB. Teams × this number can be more than the disk has, because few use all of it. **Administration** shows what they really use, and changes it for one team |
| `VISITOR_SIGNALS` | Signals that somebody without a team sees at once in the graph | `10` | In a team, it is 500. Less makes more people join one |
| `CURRENCY` | The currency of all prices and bills | `EUR` | Three letters, such as `USD` or `CHF`. Choose it before the first bill: nothing is converted. The prices are set in the tool, see [Prices and bills](../../README.md#prices-and-bills) |
| `COST_OF_PEOPLE` | If managers see the AI costs of each person in their team | `true` | `false` until your works council has agreed, if you need this. The limits for each person still count |

### Files and cleanup

Above 80% of the disk, Meadas warns and empties **Recently deleted** earlier. Above 90%, it takes no uploads.

| Setting | What it is | If not set | How to choose |
|---|---|---|---|
| `DATA_PATH` | Folder for all recordings | Empty | Empty is a volume of Docker. Better a folder on your largest disk, such as `/srv/meas-viewer`. First run `sudo chown 10001` with this folder. Choose it before the first upload |
| `POSTGRES_PATH` | Folder for the database, only on Linux | Empty | Empty is a volume of Docker. A folder when the database should be on another, fast disk. Move it only [step by step](../../README.md#more-than-one-pc) |
| `EXPIRE_DAYS` | Days until a recording is deleted that nobody opens | `14` | Less when the disk gets full, more when people come back to old recordings. Pinned recordings stay |
| `TRASH_DAYS` | Days in which something deleted can be restored | `7` | Deleted files still need space on the disk. So less when it is full |
| `ARCHIVE_DAYS` | Days that answers of the assistant stay after their recording was deleted | `0` | `0` is as long as the workspace. Another number when you have a rule about personal data |
| `EXAMPLES` | The folder **Examples** for everyone | `true` | `false` before the first start, when you do not want it. It needs some 100 MB |

### E-mails

Without `EMAIL_HOST` there are no e-mails, and people find all news behind the bell. Try it with **Send me a test** at the end of **Administration**.

| Setting | What it is | If not set | How to choose |
|---|---|---|---|
| `EMAIL_HOST` | The mail server | Empty | Ask your IT department. Then `DEFAULT_FROM_EMAIL` and `PUBLIC_URL` are needed too |
| `EMAIL_PORT` | Its port | `25` | `587` or `25` with TLS, `465` with SSL |
| `EMAIL_USE_TLS` | Encrypts after the start (STARTTLS) | `true` | Keep it for port 587 and 25 |
| `EMAIL_USE_SSL` | Encrypts from the start | `false` | `true` for port 465, and then `EMAIL_USE_TLS=false`. Both cannot be `true` |
| `EMAIL_HOST_USER` | Name for the mail server | Empty | Only when it wants a login. This needs TLS or SSL |
| `EMAIL_HOST_PASSWORD` | Password for it | Empty | The same |
| `DEFAULT_FROM_EMAIL` | The sender | Empty | An address that the mail server accepts, such as `Meadas <meadas@example.com>` |

### AI

Meadas works without an AI. There are three ways to have one, and you can use more than one. After a change, `docker compose exec backend python -m app.check_ai` tries it.

| You want | Set |
|---|---|
| One AI for all, which the company pays, or each team with its [bill](../../README.md#prices-and-bills) | `AI_BASE_URL`, `AI_MODEL`, and `AI_API_KEY` if the AI wants a token |
| People use personal tokens, or teams a token of their own | `AI_PROVIDERS`, and `TOKEN_KEY` for the tokens of teams |
| People use their GitHub Copilot | `COPILOT_CLIENT_ID`, `COPILOT_CLIENT_SECRET`, `COMPOSE_PROFILES` |

| Setting | What it is | If not set | How to choose |
|---|---|---|---|
| `AI_BASE_URL` | Address of your AI | Empty | Without `/chat/completions`, for example `http://ai.example.com:8000/v1`. Not `localhost`, which is the container itself |
| `AI_MODEL` | Name of the model | Empty | As your AI calls it. Needed with `AI_BASE_URL` |
| `AI_API_KEY` | The **Meadas token** | Empty | One that belongs to the service, not to a person. The managers of the teams choose in the tool if they use it |
| `AI_PROVIDERS` | More AIs for personal tokens and team tokens | `[]` | Only those that may get names of signals, questions and parts of the knowledge. On one line, as in `.env.example` |
| `COPILOT_CLIENT_ID` | GitHub Copilot | Empty | From your GitHub App, see [GitHub Copilot](../../README.md#github-copilot) |
| `COPILOT_CLIENT_SECRET` | Its secret | Empty | The same |
| `COPILOT_MODEL` | Model of Copilot, if a person chooses none | `auto` | Keep it: Copilot chooses |
| `AI_LIST_CHARS` | Most letters of signals and results in one question | `40000` | These are about 15,000 tokens. Less for a model with a small context |
| `AI_MAX_TOKENS` | Most tokens of one answer | `4000` | `16000` for a model that thinks before it answers. `0` is no limit |
| `AI_TIMEOUT` | Seconds for one answer, 10 to 270 | `90` | More, such as `180`, when a slow model often does not finish |
| `AI_DAY_TOKENS` | Tokens of each member in a day with the **Meadas token** | `0` | `0` is no limit. One question about a cause needs about 200,000. So `1000000` are about 5 questions a day |
| `AI_FIRST_LOOK` | The server looks at the usual places before the assistant begins | `true` | Keep it. The server does it without the AI |
| `AI_CORRECTIONS` | How often the assistant may correct its answer, 0 to 5 | `2` | More is better and costs more tokens. `0` when tokens are short |

### Source code, Jira and tokens

| Setting | What it is | If not set | How to choose |
|---|---|---|---|
| `AI_SOURCE_CODE` | If the assistant may read source code and send parts of it to the AI | `off` | `off` until your company has allowed it. `server`: only to the AI of `AI_BASE_URL` with its token. `all`: also to the AIs of personal and team tokens |
| `GITHUB_HOSTS` | Servers from which people can import source code | `["github.com", "bitbucket.org"]` | Add the name of your own server. `[]` switches it off |
| `JIRA_URL` | Your Jira servers | Empty | For example `["example.atlassian.net"]`. The text of a ticket goes to the AI |
| `TOKEN_KEY` | Lets people keep their tokens for Jira, GitHub and Bitbucket, and teams a token for the AI | Empty | Empty: people enter them after each sign-in, and teams cannot have one. Else make one with `openssl rand -base64 32`, and keep it away from the backups. With a new key, people and managers enter their tokens again |

### Backups

Meadas makes no backup until you switch it on. The storage has to be on another machine, see [Backup](../../README.md#backup).

| Setting | What it is | If not set | How to choose |
|---|---|---|---|
| `COMPOSE_PROFILES` | Extra programs | Empty | `backup`, `copilot`, or both: `backup,copilot` |
| `BACKUP_S3_ENDPOINT` | Address of MinIO or another S3 storage | Empty | That of the API, such as `https://minio.example.com:9000`. Not `localhost` |
| `BACKUP_S3_BUCKET` | The bucket | Empty | One that nothing else uses, such as `meadas` |
| `BACKUP_S3_ACCESS_KEY` | Its key | Empty | A key only for this bucket |
| `BACKUP_S3_SECRET_KEY` | The secret of the key | Empty | The same |
| `BACKUP_S3_REGION` | The region | `us-east-1` | Keep it for MinIO. For a cloud storage, the region of the bucket |
| `BACKUP_SCHEDULE` | When | `30 2 * * *` | How much work can you lose? Every night is right for most. `'0 */2 * * *'` is every 2 hours. Always between single quotes |
| `BACKUP_TIMEZONE` | The time zone of it | `UTC` | Yours, such as `Europe/Berlin` |
| `BACKUP_KEEP_DAYS` | Days that old backups stay | `14` | Longer than it takes until somebody notices a loss. More needs more space |

### Monitoring

Meadas tells the administrators itself when a part of it does not work, see [Monitoring](../../README.md#monitoring). This is only for a monitoring system of your own.

| Setting | What it is | If not set | How to choose |
|---|---|---|---|
| `METRICS_TOKEN` | Lets Prometheus read numbers at `/api/metrics` | Empty | Empty: they are not there. Else make one with `openssl rand -hex 32`, and give it to Prometheus |

### Several PCs

Leave these three as they are on one PC. See [More than one PC](../../README.md#more-than-one-pc).

| Setting | What it is | If not set | How to choose |
|---|---|---|---|
| `LOCAL_PATH` | Folder for temporary files of this PC, when `DATA_PATH` is shared | Empty | A folder on a fast disk in this PC. Never share it |
| `LOAD_BALANCERS` | IP addresses of the load balancers | Empty | With spaces between them: `10.0.10.11 10.0.10.12` |
| `STOP_WAIT` | How long open requests can finish at a stop | `10s` | `5m` with a load balancer. On one PC, nobody could work meanwhile |

### Not in this file

Some values are only in `backend/app/core/config.py`, because nearly nobody has to change them. Writing them into `.env` does nothing until you pass them on, see [A setting](#a-setting).

| Value | What it is | Now |
|---|---|---|
| `MAX_UPLOAD_BYTES` | Largest file | 10 GB |
| `SPACE_FACTOR` | Free space that an upload needs, as a multiple of its size | 2.5 |
| `DISK_WARN_PERCENT` | Meadas warns, and empties **Recently deleted** | 80 |
| `DISK_BLOCK_PERCENT` | Meadas takes no uploads | 90 |
| `SESSION_HOURS` | Hours until people sign in again | 12 |

`docker-compose.dev.yml` sets others itself, such as `DATABASE_URL`, `REDIS_URL`, `DATA_DIR` and `MODELS_URL`. Do not change them.

## Security

- **Sign-in:** Microsoft checks the person. Meadas keeps no password and no Microsoft token. The cookie is only stored as a hash.
- **Rights:** a recording belongs to a workspace, and only the people of this workspace see it, until its owner shares it with everyone. An administrator can open every workspace.
- **Other websites** cannot change anything in the name of a person. The server compares the address, and the page may only load its own scripts.
- **Tokens** of people for the AI, Jira, GitHub and Bitbucket are encrypted, and the database has no key for them. So a copy of it opens no token.
- **Access keys** let a program upload to one workspace, and nothing else. The database only has their hash. An endpoint refuses them until it is marked with `with_key`, see [Access keys](../../README.md#access-keys).
- **The AI** gets names of signals, values that were calculated, and texts. It gets no frames, no names of files, and of a curve only a few points. It gets source code only when `AI_SOURCE_CODE` allows it. [The assistant](../../README.md#the-assistant) says exactly what is sent. Its answer is a suggestion: the server checks it, and a person confirms it.
- **Files of people are never trusted.** Names in a ZIP file never become paths on the disk, and description files of ECUs are read in a process of their own with limits for time and memory.

## Read more

| Document | What it explains |
|---|---|
| [README, How it works](../../README.md#how-it-works) | Uploads in detail, and all rules worth knowing before changing code |
| [The AI Assistant](../design/ai-assistant.md) | How it works step by step, and how good it is |
| [Parts that can be separated](../design/agent-platform.md) | The borders between the assistant, the knowledge and the rest |
| [Knowledge](../design/knowledge-hub.md) | How knowledge is shared between teams |
| [Source code](../design/source-code.md) | How the assistant reads the code of a control unit |
| [How recordings are stored](../design/measurement-files.md) | The original, the Parquet copy, and how samples get small |
| [Several PCs](../design/load-balancer.md) | Servers, storage and load balancer for more people |
| [The manual](../manual/README.md) | How its text and pictures are made |
| [The part in Rust](../../backend/native/README.md) | What it reads and writes, and how fast |

This page is also in Meadas: administrators open it with **For developers**, at the top of **Administration**. Others cannot open it there. It is made from the same text, so a change here is also there after the next update. Never write a secret here: the files of the web page are not behind the login.

As one file for the browser: `node docs/developer/build.mjs`. It needs [pandoc](https://pandoc.org/installing.html), and writes into `docs/developer/build`.

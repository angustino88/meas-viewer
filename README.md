# Measurement Viewer

Browser-based viewer for automotive measurement files and CAN logs. Read-only: recordings are never changed.

![CAN log with DBC decoding, charts and trace](docs/can-trace.png)

- **Files:** MF4, MDF, BLF and ASC, up to 10 GB, with uploads that continue after a dropped connection
- **Charts:** many signals, separate or shared charts, zoom and pan on one common time axis
- **Two probes (P1, P2):** values from the original samples, difference, and min/max/mean/RMS between them
- **CAN trace:** every frame with ID, data and flags, with or without a DBC
- **DBC decoding:** attach DBC files per CAN channel, expand a frame to see its signals, draw any signal
- **J1939:** messages are matched by PGN, and each source address has its own signals
- **Time:** whole nanoseconds everywhere
- **Cleanup:** files are deleted 14 days after they were last opened, unless you pin them

## Start with Docker

```bash
cp .env.example .env      # set POSTGRES_PASSWORD
docker compose up --build -d
```

Open http://localhost:8080.

> **There is no login yet.** Anyone who can open the page can see, upload and delete every file. The server
> therefore only listens on `127.0.0.1` until you change `BIND_ADDRESS` in `.env`. It also has no HTTPS of its own.

## Try it without real data

The sample generator writes an MF4, a BLF, an ASC and two DBC files. Attach `sample.dbc` to CAN 1 and
`sample_j1939.dbc` to CAN 2.

```bash
cd backend && python -m app.samples ../samples
```

## Develop

Python 3.12 or newer and Node 22. No Docker, PostgreSQL or Redis needed: by default the API uses SQLite and
runs jobs in its own process.

```bash
cd backend
python -m venv .venv && . .venv/bin/activate
pip install -r requirements.lock -e '.[dev]'
mkdir -p data && alembic upgrade head
uvicorn app.main:app --reload --reload-dir app    # http://localhost:8000/api/docs
pytest
```

```bash
cd frontend
npm install
npm run dev                                        # http://localhost:5173
npm test
```

## How it works

```text
Browser ── Nginx ── FastAPI ── PostgreSQL   files, signals, jobs
                       │  └─── Redis ── Celery workers
                       │                  heavy: MF4 conversion, BLF/ASC indexing
                       │                  light: DBC decoding, cleanup
                       └── DuckDB ── Parquet on the local disk
```

| Folder | Content |
|---|---|
| `backend/app/parsers` | MF4/MDF and BLF/ASC reading |
| `backend/app/decoders` | DBC matching, J1939, fast NumPy decoder |
| `backend/app/processing` | indexing, conversion, decoding, display downsampling |
| `backend/app/query` | charts, probes, statistics and trace from Parquet |
| `backend/app/services` | jobs, cleanup, DBC management |
| `frontend/src/features` | file list, charts and probes, CAN trace |

Rules worth knowing before changing code:

- Charts may show reduced data. **Probes and statistics always read the original samples.**
- An API request never opens an original file. If a signal is not converted yet, a job is queued and the API answers 202.
- BLF times are read relative to the start. Absolute epoch seconds in a float are only accurate to about 238 ns.
- The `jobs` table is the source of truth. Redis only carries job IDs, so a lost or repeated message does no harm.
- `cantools` is the reference for the NumPy decoder; the tests compare both on random DBC layouts.

Settings are environment variables that start with `MV_`, listed in `backend/app/core/config.py`.

## Not included yet

- Login, projects and per-user quotas
- Saved workspaces and comparing several recordings
- Raw CAN frames stored inside MF4 files (these groups are skipped with a note)
- J1939 messages longer than 8 bytes
- ARXML, LIN, FlexRay and Ethernet
- A faster BLF reader: python-can needs roughly half an hour for an 8 GB BLF file

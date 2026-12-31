# Todo — a small todo list backed by PostgreSQL

One page, a small FastAPI backend, one table. No login, no lists/tags/dates.
Built as a DKubeX workspace app: it is served under `$DKUBEX_BASE_PATH`
(e.g. `/workspace/admin/todo/`) on the workspace-allocated `$PORT`.

## Features

- Add a task (Enter or **Add**)
- See all tasks, newest first
- Mark done / not done (checkbox)
- Edit a title (Edit, then Enter / Esc)
- Delete (with confirmation)
- Titles cannot be empty ("Task title cannot be empty.") and are capped at 200 chars

## Files

| Path | Purpose |
|---|---|
| `main.py` | FastAPI app: API (`/api/tasks`, `/api/health`) + serves the page & static files, all under `$DKUBEX_BASE_PATH` |
| `static/index.html`, `static/app.js`, `static/style.css` | The single-page UI (plain JS/CSS) |
| `run.sh` | Ensures the DB is up (`start-db.sh`), then starts uvicorn on `0.0.0.0:$PORT` with `--root-path $DKUBEX_BASE_PATH` |
| `start-db.sh` | Self-healing PostgreSQL: reinstalls from `debs/`, re-inits `pgdata/`, starts the server, creates role + DB. Idempotent. |
| `pgdata/` | Postgres data directory — on the persistent volume, so tasks survive a pod restart |
| `debs/` | Pre-downloaded Postgres .debs for reinstalling after a pod restart (the pod root fs is ephemeral) |
| `.venv/` | Dedicated virtualenv (created from the system Python 3.14) |
| `.env` | `DATABASE_URL` (the app also reads it from the environment; a real env var wins) |
| `.env.example` | Copy of the `.env` format |
| `requirements.txt` | fastapi, uvicorn[standard], psycopg2-binary, python-dotenv |

## Running

In the workspace (one command):

```bash
bash run.sh          # from this directory; loads .dkubex-app.env itself
```

The app is published as the **Todo** tile (`d3x app create ...` already done);
open it from the DKubeX rail.

## Running locally (without the workspace)

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env    # set DATABASE_URL to your local Postgres
bash run.sh             # or: uvicorn main:app --port 20000
```

The page is then served at `/` (empty `DKUBEX_BASE_PATH`).

## Database

PostgreSQL 18, local, no Docker. Data lives in `./pgdata` (persistent volume),
role `todo`, database `todo`, password from `.env`. `start-db.sh` rebuilds all
of it automatically if the pod's ephemeral root filesystem has been wiped.

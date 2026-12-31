# Todo — a small todo list backed by PostgreSQL

One page, a small FastAPI backend, one table. No login of its own, no
lists/tags/dates. Built to the DKubeX platform app standard: identity comes
from the gateway (`X-Auth-Request-*` headers, verified against a per-app
gateway token), it is served under `$DKUBEX_BASE_PATH`, and it reads the
platform theme from `localStorage['dkubex-ui-theme']`.

```
todo_app/   the application (FastAPI + PostgreSQL + vanilla JS)
todo-app/   the DKubeX Helm chart (the platform package for this app)
```

## Features

- Add a task (Enter or **Add**)
- See all tasks, newest first
- Mark done / not done (checkbox)
- Delete (with confirmation)
- Titles cannot be empty ("Task title cannot be empty.") and are capped at 200 chars

## Application (`todo_app/`)

| Path | Purpose |
|---|---|
| `main.py` | FastAPI app: API (`/api/todos*`, `/health`) + serves the page and static files, all bare and under `$DKUBEX_BASE_PATH` |
| `static/index.html`, `static/app.js`, `static/style.css` | The single-page UI (plain JS/CSS) |
| `Dockerfile` | Runtime-only image, non-root (uid 1000) |
| `run.sh` | Workspace launcher: ensures the DB is up, then starts uvicorn on `0.0.0.0:$PORT` with `--root-path $DKUBEX_BASE_PATH` |
| `start-db.sh` | Self-healing local PostgreSQL (reinstall from `debs/`, re-init `pgdata/`, start, create role + DB). Idempotent. Workspace-mode only. |
| `requirements.txt` | fastapi, uvicorn[standard], psycopg2-binary, python-dotenv |

### Platform contract (implemented in `main.py`)

- **Identity**: reads `X-Auth-Request-User`/`-Email`/`-Role`; returns **401** when absent.
  No app-level login, no redirects to a login page.
- **Gateway token**: the `X-Auth-Request-*` headers are only trusted when
  accompanied by `X-Auth-Request-Gateway-Token` HMAC-signed with the app's
  gateway key (`GATEWAY_TOKEN` env var; dkubeio/dkubex#1067). Without a key
  every request is refused, unless `DEV_USER` is set for local development.
- **Base path**: every route is registered both bare and under
  `$DKUBEX_BASE_PATH`; uvicorn runs with `--root-path`.
- **Theme**: the client reads `localStorage['dkubex-ui-theme']`
  (`dark` | `light` | `system`, default `dark`).
- **Per-user data**: every todo row carries the user it belongs to.

### Running in the workspace

```bash
bash run.sh          # from todo_app/; loads .dkubex-app.env itself
```

The app is published as a tile via `d3x app create` (see `.dkubex-app.env`).

### Running locally (no workspace, no Docker)

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env    # set DATABASE_URL to a local Postgres
DEV_USER=admin uvicorn main:app --port 8000
```

### Building the image

```bash
docker build -t ghcr.io/sharmistha2023/todo:1.0.0 todo_app/
```

## Helm chart (`todo-app/`)

A conformant DKubeX app chart (see `Chart.yaml` → `annotations.dkubex`):

- `dependencies: [postgres]` — the platform provisions a database and injects
  `postgres.db_url`; the chart maps it to `DATABASE_URL`.
- `routing.type: basepath` — `templates/httproute.yaml` routes
  `PathPrefix: /todo` on the shared `traefik-gateway` with the `cookie-auth`
  middleware (SSO + identity headers).
- `templates/secret.yaml` — holds `GATEWAY_TOKEN` (generated if unset).
- Image: `ghcr.io/sharmistha2023/todo:1.0.0` (see `values.yaml`).

Validate:

```bash
python3 <path-to-package-app-skill>/scripts/validate_chart.py todo-app/
```

## Helm chart repository (this repo's `gh-pages` branch)

The `gh-pages` branch serves the packaged chart as a Helm repository:

- `index.yaml` — the Helm repo index
- `charts/todo-<version>.tgz` — the packaged chart

Add it:

```bash
helm repo add sharmistha2023-todo https://sharmistha2023.github.io/todo/
helm search repo todo --repo sharmistha2023-todo
```

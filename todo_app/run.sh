#!/usr/bin/env bash
# Start the todo app in the workspace.
#
# Publish it first (writes .dkubex-app.env next to this script):
#
#   d3x app create --name todo --display-name "Todo" \
#                  --description "A small todo list backed by PostgreSQL" --icon icon.svg
#
# Nothing supervises the app, so this is what actually makes the tile serve
# something — leave it running (or run it under tmux/nohup).
set -euo pipefail
cd "$(dirname "$0")"

# Make sure PostgreSQL is up and the todo database exists (self-heals after a
# pod restart; a no-op when the server is already healthy).
bash start-db.sh

# PORT and DKUBEX_BASE_PATH come from the workspace, not from this file.
# `set -a` exports everything the env file defines so the server inherits it.
set -a
. ./.dkubex-app.env
set +a

# The dedicated virtualenv lives in .venv (created from the system Python).
# --root-path is what makes FastAPI generate correct URLs behind the workspace
# prefix; --host 0.0.0.0 is required because nginx reaches the app over the
# pod's loopback interface.
exec ./.venv/bin/python -m uvicorn main:app \
  --host 0.0.0.0 --port "$PORT" --root-path "$DKUBEX_BASE_PATH"

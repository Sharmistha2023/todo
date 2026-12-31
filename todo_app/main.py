"""A tiny todo list: FastAPI + PostgreSQL + vanilla JS.

Serves under DKUBEX_BASE_PATH (e.g. /workspace/admin/todo) or bare /.
The workspace/gateway does not strip the prefix, so every route is registered
both bare and under the prefix.

DKubeX platform contract:
- Identity comes from the gateway's X-Auth-Request-* headers. Any pod could
  forge them, so they only count together with an X-Auth-Request-Gateway-Token
  signed with this app's gateway key (dkubeio/dkubex#1067). Without a key
  (GATEWAY_TOKEN) every request is refused, outside local development (DEV_USER).
- A request with no identity returns 401.
- The theme comes from localStorage['dkubex-ui-theme'] on the client side.

Per-user data: every todo row carries the user it belongs to, so users of the
same install see only their own list.
"""
import hashlib
import hmac
import html
import json
import os
import time

import psycopg2
import psycopg2.extras
from dotenv import load_dotenv
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

load_dotenv()

DATABASE_URL = os.environ["DATABASE_URL"]
DKUBEX_BASE_PATH = os.environ.get("DKUBEX_BASE_PATH", "")
PREFIX = DKUBEX_BASE_PATH.rstrip("/")
PORT = int(os.environ.get("PORT", "8080"))
GATEWAY_TOKEN = os.environ.get("GATEWAY_TOKEN", "")  # this app's key in dkubex-gateway-token
DEV_USER = os.environ.get("DEV_USER", "")  # local development only: pretend this user is logged in
HERE = os.path.dirname(os.path.abspath(__file__))

app = FastAPI()


def _paths(p: str) -> list[str]:
    """Every path a route must answer on: bare, and under the base-path prefix."""
    paths = [p]
    if PREFIX:
        paths.append(PREFIX + p if p != "/" else PREFIX)
        if p == "/":
            paths.append(PREFIX + "/")
    return list(dict.fromkeys(paths))  # dedupe, keep order


def _route(method: str, p: str, **kwargs):
    """Register `func` (from the calling frame) on every alias of `p`."""
    def deco(func):
        for path in _paths(p):
            app.add_api_route(path, func, methods=[method.upper()], **kwargs)
        return func
    return deco


def _sign(key: str, exp: int, user: str, email: str, role: str) -> str:
    """The gateway's token for an identity, for the app whose key is `key`."""
    msg = f"v1\n{exp}\n{user}\n{email}\n{role}"
    return f"v1.{exp}." + hmac.new(key.encode(), msg.encode(), hashlib.sha256).hexdigest()


def _token_valid(key: str, token: str, user: str, email: str, role: str, now: float) -> bool:
    try:
        version, exp, _ = token.split(".")
        if version != "v1" or int(exp) < now:
            return False
    except ValueError:
        return False
    return hmac.compare_digest(_sign(key, int(exp), user, email, role).encode(), token.encode())


def _identity(request: Request) -> str:
    """Resolve and verify the caller. Returns a user name, or raises ValueError."""
    h = request.headers
    user = h.get("x-auth-request-user", "")
    if not user:
        if DEV_USER:
            return DEV_USER
        raise ValueError("Not authenticated")
    if DEV_USER and not GATEWAY_TOKEN:
        return DEV_USER  # local dev
    if not GATEWAY_TOKEN:
        raise ValueError("This app has no DKubeX gateway key, so it can't check who you are")
    if not _token_valid(
        GATEWAY_TOKEN,
        h.get("x-auth-request-gateway-token", ""),
        user,
        h.get("x-auth-request-email", ""),
        h.get("x-auth-request-role", ""),
        time.time(),
    ):
        raise ValueError("Identity headers were not signed by the DKubeX gateway")
    return user


def _db():
    return psycopg2.connect(DATABASE_URL, connect_timeout=10)


def _todo(row) -> dict:
    return {
        "id": row["id"],
        "text": row["text"],
        "done": row["done"],
        "created_at": row["created_at"].isoformat(),
    }


@app.on_event("startup")
async def _startup():
    with _db() as db:
        with db.cursor() as cur:
            cur.execute(
                """CREATE TABLE IF NOT EXISTS todos (
                    id SERIAL PRIMARY KEY,
                    "user" TEXT NOT NULL,
                    text TEXT NOT NULL,
                    done BOOLEAN NOT NULL DEFAULT FALSE,
                    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
                )"""
            )
            # Rows from older single-user builds: claim them for the dev user.
            cur.execute(
                'ALTER TABLE todos ADD COLUMN IF NOT EXISTS "user" TEXT NOT NULL DEFAULT \'dev\''
            )


@_route("get", "/health")
async def health():
    try:
        with _db() as db:
            with db.cursor() as cur:
                cur.execute("SELECT 1")
        return JSONResponse({"status": "ok"})
    except Exception as e:
        return JSONResponse({"status": "error", "detail": str(e)}, status_code=503)


@_route("get", "/", response_class=HTMLResponse)
async def index(request: Request):
    user = ""
    try:
        user = _identity(request)
    except ValueError:
        pass  # the UI stays usable; API calls get 401
    with open(os.path.join(HERE, "static", "index.html")) as f:
        template = f.read()
    base = DKUBEX_BASE_PATH or "/"
    user_attr = html.escape(user, quote=True) if user else ""
    return template.replace("__BASE__", base).replace("__USER__", user_attr)


@_route("get", "/api/todos")
async def list_todos(request: Request):
    try:
        user = _identity(request)
    except ValueError as e:
        return JSONResponse({"detail": str(e)}, status_code=401)
    with _db() as db:
        with db.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
            cur.execute(
                'SELECT id, text, done, created_at FROM todos WHERE "user" = %s ORDER BY id', (user,)
            )
            rows = cur.fetchall()
    return [_todo(r) for r in rows]


@_route("post", "/api/todos")
async def create_todo(request: Request):
    try:
        user = _identity(request)
    except ValueError as e:
        return JSONResponse({"detail": str(e)}, status_code=401)
    try:
        body = await request.json()
    except json.JSONDecodeError:
        return JSONResponse({"detail": "invalid JSON body"}, status_code=400)
    text = str(body.get("text", "")).strip()
    if not text:
        return JSONResponse({"detail": "text is required"}, status_code=400)
    with _db() as db:
        with db.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
            cur.execute(
                'INSERT INTO todos ("user", text) VALUES (%s, %s) '
                'RETURNING id, text, done, created_at',
                (user, text),
            )
            row = cur.fetchone()
    return _todo(row)


@_route("post", "/api/todos/{todo_id}/toggle")
async def toggle_todo(todo_id: int, request: Request):
    try:
        user = _identity(request)
    except ValueError as e:
        return JSONResponse({"detail": str(e)}, status_code=401)
    with _db() as db:
        with db.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
            cur.execute(
                'UPDATE todos SET done = NOT done WHERE id = %s AND "user" = %s '
                'RETURNING id, text, done, created_at',
                (todo_id, user),
            )
            row = cur.fetchone()
    if not row:
        return JSONResponse({"detail": "not found"}, status_code=404)
    return _todo(row)


@_route("delete", "/api/todos/{todo_id}")
async def delete_todo(todo_id: int, request: Request):
    try:
        user = _identity(request)
    except ValueError as e:
        return JSONResponse({"detail": str(e)}, status_code=401)
    with _db() as db:
        with db.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
            cur.execute(
                'DELETE FROM todos WHERE id = %s AND "user" = %s RETURNING id', (todo_id, user)
            )
            row = cur.fetchone()
    if not row:
        return JSONResponse({"detail": "not found"}, status_code=404)
    return {"deleted": todo_id}


# Static assets (app.js, style.css, icon.svg), bare and under the base-path prefix.
app.mount(PREFIX + "/static", StaticFiles(directory=os.path.join(HERE, "static")), name="static")

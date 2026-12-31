#!/usr/bin/env bash
# Make sure PostgreSQL is running and the `todo` database exists, then exit 0.
#
# Why this script exists: the workspace pod's root filesystem is ephemeral, so
# a pod restart wipes the Postgres install and its data directory. Everything
# here therefore lives on the persistent volume (pgdata/ and debs/ next to
# this script) and is rebuilt from scratch when missing:
#
#   1. server binaries missing?  -> reinstall from debs/ (pre-downloaded, also persistent)
#   2. data directory missing?   -> initdb it
#   3. server not running?       -> pg_ctl start
#   4. role/database missing?    -> create them (password from .env DATABASE_URL)
#
# Everything is idempotent: if the server is already healthy the script does
# almost nothing.
set -uo pipefail

APP_DIR="$(cd "$(dirname "$0")" && pwd)"
PGDATA="$APP_DIR/pgdata"
PGPORT=5432
DEBS="$APP_DIR/debs"
# The app runs as a normal user; root is needed for pg_ctl/initdb/dpkg.
# The server binaries live in /usr/lib/postgresql/<ver>/bin, which is not on the
# postgres user's PATH, so resolve the version dir explicitly.
PG_BIN="$(ls -d /usr/lib/postgresql/*/bin 2>/dev/null | sort -V | tail -1)"
ASPG() { sudo runuser -u postgres -- "$PG_BIN/$1" "${@:2}"; }
ASPG_ANY() { # for commands not in $PG_BIN (e.g. psql lives in /usr/bin)
    sudo runuser -u postgres -- "$@";
}

# Parse the password out of DATABASE_URL (postgresql://user:pass@host:port/db).
PGPASS=$(cd "$APP_DIR" && ./.venv/bin/python - <<'PY'
from urllib.parse import urlparse
import os
u = urlparse(os.environ.get("DATABASE_URL", "postgresql://todo:todo@127.0.0.1:5432/todo"))
print(u.password or "")
PY
)
PGUSER="todo"
PGDB="todo"

# Already healthy? (server up AND role present)
if ASPG_ANY psql -h 127.0.0.1 -p "$PGPORT" -d postgres -tAc \
     "SELECT 1 FROM pg_roles WHERE rolname='$PGUSER'" 2>/dev/null | grep -q 1; then
    exit 0
fi

echo "[start-db] preparing PostgreSQL (first boot or after pod restart)..." >&2

# The postgres user must traverse the path to $PGDATA. Ancestors under $HOME
# may be 700/750 (no world traverse); grant o+x on each (best-effort; these
# dirs sit on the persistent volume, so the fix survives a pod restart).
{
  set +e
  p="$(dirname "$PGDATA")"
  while [ "$p" != "/" ] && [ -n "$p" ]; do
    sudo chmod o+x "$p" >/dev/null 2>&1 || true
    p="$(dirname "$p")"
  done
} >/dev/null 2>&1

# 0) this container's PAM does not let root `su` without a password; make it so
#    (a Postgres postinst uses `su`, which would otherwise hang on a prompt).
if [ -f /etc/pam.d/su ] && ! grep -q '^auth.*sufficient.*pam_rootok' /etc/pam.d/su 2>/dev/null; then
    sudo sed -i 's|^#auth       sufficient pam_rootok.so|auth       sufficient pam_rootok.so|' /etc/pam.d/su 2>/dev/null || true
fi

# 1) postgres system user
if ! id postgres >/dev/null 2>&1; then
    sudo useradd --system --home /var/lib/postgresql --no-create-home --shell /usr/sbin/nologin postgres
fi
sudo mkdir -p /var/run/postgresql && sudo chown postgres:postgres /var/run/postgresql

# 2) server binaries
if [ -z "$PG_BIN" ] || ! ASPG initdb --version >/dev/null 2>&1; then
    if ls "$DEBS"/postgresql-18_*.deb >/dev/null 2>&1; then
        echo "[start-db] installing PostgreSQL from $DEBS ..." >&2
        sudo env DEBIAN_FRONTEND=noninteractive dpkg -i \
            --force-confdef --force-confold \
            "$DEBS"/locales_*.deb \
            "$DEBS"/postgresql-client-common_*.deb \
            "$DEBS"/postgresql-client-18_*.deb \
            "$DEBS"/postgresql-18_*.deb \
            "$DEBS"/postgresql-18-jit_*.deb >/dev/null 2>&1 || \
        sudo env DEBIAN_FRONTEND=noninteractive dpkg --configure -a >/dev/null 2>&1 || true
    fi
    PG_BIN="$(ls -d /usr/lib/postgresql/*/bin 2>/dev/null | sort -V | tail -1)"
    ASPG initdb --version >/dev/null 2>&1 || { echo "[start-db] PostgreSQL still unavailable" >&2; exit 1; }
fi

# 3) data directory
if [ ! -f "$PGDATA/PG_VERSION" ]; then
    echo "[start-db] running initdb on $PGDATA ..." >&2
    mkdir -p "$PGDATA"
    sudo chown -R postgres:postgres "$PGDATA"
    sudo chmod 700 "$PGDATA"
    ASPG initdb -D "$PGDATA" --auth=trust -E UTF8 >/dev/null
fi

# 4) start the server
if ! ASPG pg_ctl -D "$PGDATA" status >/dev/null 2>&1; then
    echo "[start-db] starting PostgreSQL on port $PGPORT ..." >&2
    ASPG pg_ctl -D "$PGDATA" \
        -o "-p $PGPORT -c listen_addresses=127.0.0.1 -c unix_socket_directories=/var/run/postgresql" \
        -l "$PGDATA/server.log" start
fi

for _ in $(seq 1 30); do
    if pg_isready -h 127.0.0.1 -p "$PGPORT" >/dev/null 2>&1; then break; fi
    sleep 1
done
pg_isready -h 127.0.0.1 -p "$PGPORT" >/dev/null 2>&1 || { echo "[start-db] PostgreSQL did not come up" >&2; exit 1; }

# 5) role + database (idempotent; password comes from .env so it survives restarts)
ASPG_ANY psql -h 127.0.0.1 -p "$PGPORT" -d postgres -v ON_ERROR_STOP=1 -q <<SQL
DO \$\$
BEGIN
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = '$PGUSER') THEN
        CREATE ROLE $PGUSER LOGIN PASSWORD '$PGPASS';
    END IF;
END
\$\$;
SELECT 'CREATE DATABASE $PGDB OWNER $PGUSER'
WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = '$PGDB')
\gexec
SQL

echo "[start-db] ready" >&2

#!/usr/bin/env bash
# Omega runs migrations before serving. Only non-production environments
# may start without a working database, for local development and testing.
set -u
mode="${LUQI_ENV:-development}"
database_unavailable() {
  if [[ "${mode,,}" == production ]]; then
    echo "[start] PRODUCTION BOOT REFUSED - $1" >&2
    exit 1
  fi
  echo "[start] WARNING: $1 Booting DEGRADED." >&2
}

case "${DATABASE_URL:-}" in
  postgres://?*|postgresql://?*|postgresql+psycopg2://?*)
    # SQLAlchemy uses the postgresql dialect even for legacy provider URLs.
    if [[ "$DATABASE_URL" == postgres://* ]]; then
      export DATABASE_URL="postgresql://${DATABASE_URL#postgres://}"
    fi
    echo "[start] Applying PostgreSQL migrations."
    if alembic upgrade head; then
      echo "[start] schema at head"
    else
      database_unavailable "PostgreSQL migration failed."
    fi
    ;;
  '')
    database_unavailable "DATABASE_URL is required for PostgreSQL."
    ;;
  *)
    database_unavailable "Unsupported or malformed PostgreSQL configuration."
    ;;
esac
exec uvicorn core.main:app --host 0.0.0.0 --port "${PORT:-8000}" --proxy-headers

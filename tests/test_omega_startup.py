"""Offline startup, health and extraction regressions for the Python 3.12 image."""
import io
from pathlib import Path
import subprocess
from unittest.mock import patch

import pytest

from omega.content_extractor import extract_key_facts
from scripts.omega_health import check_local, healthy

ROOT = Path(__file__).resolve().parents[1]
OK = b'{"service":"omega-luqi-ai","status":"operational"}'


def test_extractor_mirrors_compile_and_match():
    path = Path("omega/content_extractor.py")
    source = (ROOT / path).read_bytes()
    assert source == (ROOT / "legacy/omega-super-ai-v25.1.0" / path).read_bytes()
    compile(source, str(path), "exec")


@pytest.mark.parametrize("phrase", [
    "raised $12.75 million", "secured $1,234,567.89",
    "valued at $5.6 billion", "market cap of $65,000",
    "employs 1,250 people", "has over 500 employees",
    "revenue was $2.32 million", "income of $55,000",
])
def test_complete_numeric_fact(phrase):
    assert phrase in extract_key_facts("The sample company " + phrase + ".")


@pytest.mark.parametrize("phrase", [
    "raised $unknown", "valued at $123,45", "employs some staff",
    "revenue was $not available", "raised $123millionaire",
])
def test_no_partial_numeric_fact(phrase):
    assert not extract_key_facts("The sample company " + phrase + ".")


@pytest.mark.parametrize("value,expected", [
    (OK, True), (OK.ljust(4096), True), (OK.ljust(4097), False),
    (b'{"service":"other","status":"operational"}', False),
    (b'{"service":"omega-luqi-ai","status":"degraded"}', False),
    (OK[:-1] + b',"status":"operational"}', False),
    (OK[:-1] + b',"n":{"x":1,"x":2}}', False),
    (OK[:-1] + b',"n":1e999}', False), (OK[:-1] + b',"n":NaN}', False),
    (b'[]', False), (b'\xff', False), (b'', False),
])
def test_strict_health(value, expected):
    assert healthy(io.BytesIO(value)) is expected


@pytest.mark.parametrize("status", [200, 204, 301, 302, 303, 307, 308, 503])
def test_no_redirects(status):
    with patch("scripts.omega_health.HTTPConnection") as connection:
        http = connection.return_value
        response = http.getresponse.return_value.__enter__.return_value
        response.status = status
        response.read.return_value = OK
        assert check_local(8123) is (status == 200)
        connection.assert_called_once_with("127.0.0.1", 8123, timeout=4)
        http.request.assert_called_once_with("GET", "/v1/health")
        http.close.assert_called_once()


@pytest.mark.parametrize("url,migrate,rc", [
    ("", False, 0), ("postgres://fixture.invalid/db", True, 0),
    ("postgresql://fixture.invalid/db", True, 1),
    ("postgresql+psycopg2://fixture.invalid/db", True, 0),
    ("mysql://fixture.invalid/db", False, 0),
    ("postgres-not-a-scheme://fixture.invalid/db", False, 0),
    ("postgresql://", False, 0), ("malformed-for-test", False, 0),
])
@pytest.mark.parametrize("mode", ["development", "production", "Production"])
def test_boot_wrapper(tmp_path, url, migrate, rc, mode):
    # Only stub processes are in PATH. No provider or real database is used.
    for name, body in {
        "alembic": 'echo "$@" > migrated; exit "$RC"',
        "uvicorn": 'echo "$@" > invoked; echo "$DATABASE_URL" > child_url',
    }.items():
        stub = tmp_path / name
        stub.write_text("#!/bin/bash\n" + body + "\n")
        stub.chmod(0o700)
    env = {"LUQI_ENV": mode, "PATH": str(tmp_path), "PORT": "8123", "RC": str(rc)}
    if url:
        env["DATABASE_URL"] = url
    result = subprocess.run(["/bin/bash", str(ROOT / "start.sh")], env=env, cwd=tmp_path,
                            capture_output=True, text=True, timeout=5, check=False)
    assert not url or url not in result.stdout + result.stderr
    assert (tmp_path / "migrated").exists() is migrate
    if migrate:
        assert (tmp_path / "migrated").read_text().strip() == "upgrade head"
    if mode.lower() == "production" and (not migrate or rc):
        assert result.returncode != 0
        assert "PRODUCTION BOOT REFUSED" in result.stderr
        assert not (tmp_path / "invoked").exists()
        return
    assert result.returncode == 0
    if rc or not migrate:
        assert "DEGRADED" in result.stderr
    if url:
        assert (tmp_path / "child_url").read_text().strip() == url.replace("postgres://", "postgresql://")
    assert (tmp_path / "invoked").read_text().strip() == "core.main:app --host 0.0.0.0 --port 8123 --proxy-headers"


@pytest.mark.parametrize("url,expected", [
    (None, None), ("", None), ("mysql://fixture.invalid/db", None),
    ("postgres://", None), ("postgresql://", None), ("postgresql+psycopg2:// ", None),
    ("postgresql://fixture.invalid/db", "postgresql://fixture.invalid/db"),
    ("postgresql+psycopg2://fixture.invalid/db", "postgresql+psycopg2://fixture.invalid/db"),
    ("postgres://user:p%40ss@fixture.invalid/db?sslmode=require&application_name=postgres://",
     "postgresql://user:p%40ss@fixture.invalid/db?sslmode=require&application_name=postgres://"),
])
def test_production_app_refuses_failed_database_before_serving(monkeypatch, url, expected):
    from core import main

    monkeypatch.setenv("LUQI_ENV", "production")
    monkeypatch.setenv("LUQI_ADMIN_SECRET", "synthetic-deployment-test")
    monkeypatch.setenv("JWT_SECRET_SIGNING_KEY", "synthetic-deployment-test-only-key")
    monkeypatch.delenv("PAYSTACK_SECRET_KEY", raising=False)
    if url is None:
        monkeypatch.delenv("DATABASE_URL", raising=False)
    else:
        monkeypatch.setenv("DATABASE_URL", url)
    with patch("sqlalchemy.create_engine", side_effect=OSError("synthetic DB failure")) as create:
        with pytest.raises(RuntimeError, match="PRODUCTION BOOT REFUSED"):
            main.init_db()
        if expected is None:
            create.assert_not_called()
        else:
            create.assert_called_once_with(expected, pool_pre_ping=True)


def test_session_round_trip_with_updated_jwt(monkeypatch):
    from uuid import UUID

    from fastapi.security import HTTPAuthorizationCredentials
    from core import auth

    monkeypatch.setattr(auth, "JWT_SECRET_CLUSTER", "synthetic-only-key-for-an-offline-regression")
    user = auth.UserSessionProfile(user_id=UUID(int=7), email="fixture@example.invalid",
                                   country_code="ZAF", tier="tvet")
    token = auth.LuqiAuthManager.generate_secure_session_token(user)
    credentials = HTTPAuthorizationCredentials(scheme="Bearer", credentials=token)
    assert auth.LuqiAuthManager.verify_session_token(credentials) == user


def test_driver_and_http_client_setup_offline():
    from sqlalchemy import create_engine
    from requests import Request

    engine = create_engine("mysql+pymysql://fixture.invalid/synthetic")
    try:
        assert engine.dialect.driver == "pymysql"
    finally:
        engine.dispose()
    prepared = Request("GET", "https://fixture.invalid", params={"q": "two words"}).prepare()
    assert prepared.url == "https://fixture.invalid/?q=two+words"


def test_admin_header_still_required_and_documented(monkeypatch):
    from fastapi import Depends, FastAPI
    from fastapi.testclient import TestClient
    from core.admin_auth import API_KEY_NAME, verify_admin

    monkeypatch.setenv("LUQI_ADMIN_SECRET", "synthetic-admin-fixture")
    app = FastAPI()

    @app.get("/private", dependencies=[Depends(verify_admin)])
    def private():
        return {"ok": True}

    with TestClient(app) as client:
        for headers in ({}, {API_KEY_NAME: ""}, {API_KEY_NAME: "wrong"}):
            assert client.get("/private", headers=headers).status_code == 403
        assert client.get("/private", headers={API_KEY_NAME: "synthetic-admin-fixture"}).status_code == 200
    schema = app.openapi()
    assert schema["paths"]["/private"]["get"]["security"] == [{"APIKeyHeader": []}]
    assert schema["components"]["securitySchemes"]["APIKeyHeader"]["name"] == API_KEY_NAME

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
def test_boot_wrapper(tmp_path, url, migrate, rc):
    # Only stub processes are in PATH. No provider or real database is used.
    for name, body in {
        "alembic": 'echo "$@" > migrated; exit "$RC"',
        "uvicorn": 'echo "$@" > invoked; echo "$DATABASE_URL" > child_url',
    }.items():
        stub = tmp_path / name
        stub.write_text("#!/bin/bash\n" + body + "\n")
        stub.chmod(0o700)
    env = {"PATH": str(tmp_path), "PORT": "8123", "RC": str(rc)}
    if url:
        env["DATABASE_URL"] = url
    result = subprocess.run(["/bin/bash", str(ROOT / "start.sh")], env=env, cwd=tmp_path,
                            capture_output=True, text=True, timeout=5, check=True)
    assert not url or url not in result.stdout + result.stderr
    assert (tmp_path / "migrated").exists() is migrate
    if migrate:
        assert (tmp_path / "migrated").read_text().strip() == "upgrade head"
    if rc:
        assert "DEGRADED" in result.stdout
    if url:
        assert (tmp_path / "child_url").read_text().strip() == url.replace("postgres://", "postgresql://")
    assert (tmp_path / "invoked").read_text().strip() == "core.main:app --host 0.0.0.0 --port 8123 --proxy-headers"

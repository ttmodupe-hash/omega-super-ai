"""Check the identity of the Omega process without following redirects."""
import json
import math
import os
import sys
from http.client import HTTPConnection, HTTPException

LIMIT = 4096


def _unique(pairs):
    values = {}
    for key, value in pairs:
        if key in values:
            raise ValueError("Duplicate health field")
        values[key] = value
    return values


def _finite(value):
    result = float(value)
    if not math.isfinite(result):
        raise ValueError("Non-finite health field")
    return result


def healthy(stream):
    try:
        raw = stream.read(LIMIT + 1)
        if len(raw) > LIMIT:
            return False
        body = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique,
                          parse_float=_finite, parse_constant=_finite)
    except (ValueError, RecursionError):
        return False
    return (isinstance(body, dict) and body.get("service") == "omega-luqi-ai"
            and body.get("status") == "operational")


def check_local(port):
    if not 1 <= port <= 65535:
        return False
    client = HTTPConnection("127.0.0.1", port, timeout=4)
    try:
        client.request("GET", "/v1/health")
        with client.getresponse() as response:
            return response.status == 200 and healthy(response)
    finally:
        client.close()


if __name__ == "__main__":
    try:
        ok = healthy(sys.stdin.buffer) if sys.argv[1:] == ["--stdin"] else check_local(
            int(os.getenv("PORT", "8000")))
    except (OSError, ValueError, HTTPException):
        ok = False
    sys.exit(0 if ok else 1)

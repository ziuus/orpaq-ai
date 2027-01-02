"""Offline ASGI bridge: stdin/stdout only, no network listener or worker."""
import json
from pathlib import Path
import os
import re
import sys
from urllib.parse import urlsplit

root = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(root / "backend"))
os.chdir(root / "backend")
from fastapi.testclient import TestClient
from app.main import app
from app.services.database import db

requests = json.load(sys.stdin)
assert os.environ["SQLITE_PATH"].endswith("fixture.db")


def call(client, request):
    target = urlsplit(request["path"])
    method = request["method"]
    assert not (target.scheme or target.netloc or target.fragment)
    assert ((target.path == "/api/v1/research-candidates" and method in ("GET", "POST"))
            or (target.path == "/api/v1/leads" and method == "GET")
            or (re.fullmatch(r"/api/v1/research-candidates/[0-9a-f-]{36}", target.path) and method == "PUT"))
    assert (not target.query or (target.path == "/api/v1/research-candidates"
                                 and method == "GET"
                                 and re.fullmatch(r"cursor=[0-9a-f-]{36}", target.query)))
    response = client.request(
        method, request["path"],
        headers={"origin": "http://127.0.0.1:3000"},
        json=request.get("body"),
    )
    return {"status": response.status_code, "data": response.json()}


try:
    with TestClient(app, base_url="http://127.0.0.1:8000", client=("127.0.0.1", 50000)) as client:
        if isinstance(requests, list):
            assert 1 <= len(requests) <= 110
            print(json.dumps([call(client, request) for request in requests]))
        else:
            print(json.dumps(call(client, requests)))
finally:
    db.close()

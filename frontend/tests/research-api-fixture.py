"""Offline ASGI bridge: stdin/stdout only, no network listener or worker."""
import json
from pathlib import Path
import os
import re
import sys

root = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(root / "backend"))
os.chdir(root / "backend")
from fastapi.testclient import TestClient
from app.main import app
from app.services.database import db

request = json.load(sys.stdin)
assert ((request["path"] in ("/api/v1/research-candidates", "/api/v1/leads") and request["method"] in ("GET", "POST"))
        or (re.fullmatch(r"/api/v1/research-candidates/[0-9a-f-]{36}", request["path"]) and request["method"] == "PUT"))
assert os.environ["SQLITE_PATH"].endswith("fixture.db")
with TestClient(app, base_url="http://127.0.0.1:8000", client=("127.0.0.1", 50000)) as client:
    response = client.request(
        request["method"], request["path"],
        headers={"origin": "http://127.0.0.1:3000"},
        json=request.get("body"),
    )
    print(json.dumps({"status": response.status_code, "data": response.json()}))
db.close()

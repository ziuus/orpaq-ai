"""Run real local subprocesses that only write synthetic pipeline state."""
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from app.main import app
from app.services.database import db


class PipelineStatusTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        self.db_path = self.root / "fixture.db"
        self.db_patch = patch("app.services.database.DB_PATH", self.db_path)
        self.db_patch.start()
        self.addCleanup(self.db_patch.stop)
        self.client = TestClient(app)
        self.client.__enter__()
        self.addCleanup(db.close)
        self.addCleanup(self.client.__exit__, None, None, None)

    def run_fixture(self, code):
        script = self.root / "fixture_worker.py"
        script.write_text(code, encoding="utf-8")
        with patch("app.api.v1.routes.RESEARCH_SCRIPT", str(script)):
            response = self.client.post("/api/v1/run-pipeline", json={
                "location": "Fixture City", "category": "fixture", "limit": 1
            })
            self.assertEqual(response.status_code, 200, response.text)
            run_id = response.json()["run_id"]
            deadline = time.monotonic() + 5
            while time.monotonic() < deadline:
                rows = self.client.get("/api/v1/pipeline-runs").json()
                row = next(r for r in rows if r["id"] == run_id)
                if row["status"] != "running" and row["completed_at"]:
                    return row
                time.sleep(0.02)
            self.fail("Pipeline failed to reach a terminal state")

    def test_nonzero_exit_must_not_look_completed(self):
        row = self.run_fixture("import sys\nsys.exit(7)\n")
        self.assertEqual(row["status"], "failed")
        self.assertIn("7", row["errors"])
        self.assertEqual(row["leads_generated"], 0)
        self.assertIsNotNone(row["completed_at"])

    @staticmethod
    def writing_worker(status, returncode=0):
        return f"""
import os, sqlite3, sys
db = sqlite3.connect(os.environ["SQLITE_PATH"])
run_id = sys.argv[sys.argv.index("--run-id") + 1]
db.execute("UPDATE pipeline_runs SET status=?, businesses_found=1, leads_generated=0 WHERE id=?",
           ({status!r}, run_id))
db.commit()
db.close()
sys.exit({returncode})
"""

    def test_zero_exit_without_matching_run_receipt_fails(self):
        row = self.run_fixture("pass\n")
        self.assertEqual(row["status"], "failed")
        self.assertIn("did not acknowledge", row["errors"])

    def test_explicit_failed_status_is_not_overwritten(self):
        row = self.run_fixture(self.writing_worker("failed"))
        self.assertEqual(row["status"], "failed")
        self.assertEqual(row["businesses_found"], 1)

    def test_valid_zero_lead_result_preserves_worker_counts(self):
        row = self.run_fixture(self.writing_worker("completed"))
        self.assertEqual(row["status"], "completed")
        self.assertEqual(row["businesses_found"], 1)
        self.assertEqual(row["leads_generated"], 0)

    def test_nonzero_exit_overrides_worker_completed(self):
        row = self.run_fixture(self.writing_worker("completed", 9))
        self.assertEqual(row["status"], "failed")
        self.assertIn("9", row["errors"])

    def test_missing_worker_returns_service_unavailable_without_run(self):
        with patch("app.api.v1.routes.RESEARCH_SCRIPT", str(self.root / "missing.py")):
            response = self.client.post("/api/v1/run-pipeline", json={
                "location": "Fixture City", "category": "fixture", "limit": 1
            })
        self.assertEqual(response.status_code, 503)
        self.assertEqual(self.client.get("/api/v1/pipeline-runs").json(), [])

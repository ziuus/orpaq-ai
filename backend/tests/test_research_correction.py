"""Version-guarded local manual evidence corrections; synthetic SQLite only."""
from concurrent.futures import ThreadPoolExecutor
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient
from app.main import app
from app.services.database import db


class ResearchCorrectionTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.db_path = Path(folder.name) / "fixture.db"
        self.db_patch = patch("app.services.database.DB_PATH", self.db_path)
        self.db_patch.start()
        self.addCleanup(self.db_patch.stop)
        self.record = {
            "name": "Fixture Repair",
            "location": "Fixture City",
            "category": "repair",
            "source_url": "https://repair.example/services",
            "observed_on": "2026-01-02",
            "observation": "Repair service page had no quote form.",
            "proposed_service": "Structured quote request form",
            "benefit_hypothesis": "May reduce repetitive calls by collecting job details upfront.",
            "contact_page_url": None,
            "reviewed_public_business_record": True,
        }
        self.client = TestClient(app, base_url="http://127.0.0.1:8000", client=("127.0.0.1", 50000))
        self.client.__enter__()
        self.addCleanup(db.close)
        self.addCleanup(self.client.__exit__, None, None, None)

    def create(self):
        r = self.client.post("/api/v1/research-candidates", json=self.record)
        self.assertEqual(r.status_code, 201, r.text)
        return r.json()

    def correct(self, candidate, revision, **updates):
        return self.client.put(f"/api/v1/research-candidates/{candidate['id']}",
                               json={**self.record, **updates, "expected_revision": revision})

    def test_correct_research_and_reject_stale_write(self):
        candidate = self.create()
        updated = self.correct(candidate, 1, observation="Local fixture now shows a quote form without a callback time.")
        self.assertEqual(updated.status_code, 200, updated.text)
        self.assertEqual(updated.json()["revision"], 2)
        self.assertEqual(updated.json()["id"], candidate["id"])
        self.assertEqual(updated.json()["status"], "needs_review")
        stale = self.correct(candidate, 1, observation="Stale alternative observation must not overwrite.")
        self.assertEqual(stale.status_code, 409)
        self.assertEqual(self.client.get("/api/v1/research-candidates").json()["candidates"], [updated.json()])
        self.assertEqual(self.client.get("/api/v1/leads").json()["total"], 0)

    def test_concurrent_writes_with_same_revision_only_one_commits(self):
        from threading import Barrier
        candidate = self.create()
        barrier = Barrier(2)
        path = f"/api/v1/research-candidates/{candidate['id']}"

        def write(observation):
            # Do not enter another lifespan: the enclosing fixture owns the store.
            client = TestClient(app, base_url="http://127.0.0.1:8000", client=("127.0.0.1", 50000))
            try:
                barrier.wait(timeout=5)
                result = client.put(path, json={**self.record, "observation": observation, "expected_revision": 1})
                return result.status_code, result.json()
            finally:
                client.close()

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(write, ["First competing correction from local fixture.",
                                            "Second competing correction from local fixture."]))
        self.assertEqual(sorted(code for code, _ in results), [200, 409])
        winner = next(value for code, value in results if code == 200)
        self.assertEqual(winner["revision"], 2)
        self.assertEqual(self.client.get("/api/v1/research-candidates").json()["candidates"], [winner])

    def test_identity_and_validation_guards_keep_previous_version(self):
        candidate = self.create()
        self.assertEqual(self.correct(candidate, 1, name="Different Fixture").status_code, 409)
        self.assertEqual(self.correct(candidate, 1, location="Other City").status_code, 409)
        self.assertEqual(self.correct(candidate, True).status_code, 422)
        self.assertEqual(self.correct(candidate, 0).status_code, 422)
        self.assertEqual(self.correct(candidate, 1, reviewed_public_business_record=False).status_code, 422)
        self.assertEqual(self.correct(candidate, 1, source_url="https://repair.example/?private=fiction").status_code, 422)
        self.assertEqual(self.correct({"id": str(uuid4())}, 1).status_code, 404)
        response = self.client.put(f"/api/v1/research-candidates/{candidate['id']}",
                                   headers={"origin": "https://remote.example"},
                                   json={**self.record, "expected_revision": 1})
        self.assertEqual(response.status_code, 403)
        self.assertEqual(self.client.get("/api/v1/research-candidates").json()["candidates"], [candidate])

    def test_reverting_evidence_does_not_revalidate_stale_revision(self):
        candidate = self.create()
        self.assertEqual(self.correct(candidate, 1, observation="Changed evidence from local source fixture.").json()["revision"], 2)
        self.assertEqual(self.correct(candidate, 2).json()["revision"], 3)
        self.assertEqual(self.correct(candidate, 1).status_code, 409)
        replay = self.client.post("/api/v1/research-candidates", json=self.record)
        self.assertEqual(replay.status_code, 200)
        self.assertEqual(replay.json()["revision"], 3)

    def test_old_schema_migrates_preserving_stored_record(self):
        db.close()
        old_id = str(uuid4())
        created = "2026-01-03T00:00:00+00:00"
        with sqlite3.connect(self.db_path) as conn:
            conn.execute("DROP TABLE manual_research_candidates")
            conn.execute("""CREATE TABLE manual_research_candidates
                         (id TEXT PRIMARY KEY, identity TEXT NOT NULL UNIQUE,
                          record_json TEXT NOT NULL, created_at TEXT NOT NULL)""")
            conn.execute("INSERT INTO manual_research_candidates VALUES (?,?,?,?)",
                         (old_id, json.dumps(["fixture repair", "fixture city"]), json.dumps(self.record, sort_keys=True), created))
        db.init()
        migrated = self.client.get("/api/v1/research-candidates").json()["candidates"]
        self.assertEqual(migrated, [{**self.record, "id": old_id, "created_at": created, "status": "needs_review", "revision": 1}])
        result = self.correct(migrated[0], 1, observation="Corrected observation after reopening an older database.")
        self.assertEqual(result.status_code, 200, result.text)
        self.assertEqual(result.json()["revision"], 2)
        self.assertEqual(result.json()["created_at"], created)
        db.close()
        db.init()
        self.assertEqual(self.client.get("/api/v1/research-candidates").json()["candidates"], [result.json()])

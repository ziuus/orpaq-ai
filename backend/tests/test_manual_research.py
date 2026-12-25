"""Offline API regression for organization-level, user-reviewed research."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from app.main import app
from app.services.database import db


class ManualResearchTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        db_patch = patch("app.services.database.DB_PATH", Path(folder.name) / "fixture.db")
        db_patch.start()
        self.addCleanup(db_patch.stop)
        self.client = TestClient(app, base_url="http://127.0.0.1:8000", client=("127.0.0.1", 50000))
        self.client.__enter__()
        self.addCleanup(db.close)
        self.addCleanup(self.client.__exit__, None, None, None)
        self.record = {
            "name": "Fixture Workshop",
            "location": "Fixture City",
            "category": "repair",
            "source_url": "https://workshop.example/services",
            "observed_on": "2026-01-02",
            "observation": "The service page lists repair options, but no quote request form.",
            "proposed_service": "Structured quote request form",
            "benefit_hypothesis": "May reduce repetitive calls by collecting the job details upfront.",
            "contact_page_url": "https://workshop.example/contact",
            "reviewed_public_business_record": True,
        }

    def test_create_read_and_repeat_without_scoring_or_outreach(self):
        response = self.client.post("/api/v1/research-candidates", json=self.record)
        self.assertEqual(response.status_code, 201, response.text)
        candidate = response.json()
        self.assertEqual(candidate["status"], "needs_review")
        self.assertNotIn("lead_score", candidate)
        self.assertNotIn("outreach_message", candidate)
        again = self.client.post("/api/v1/research-candidates", json=self.record)
        self.assertEqual(again.status_code, 200)
        self.assertEqual(again.json(), candidate)
        self.assertEqual(self.client.get("/api/v1/research-candidates").json()["candidates"], [candidate])
        self.assertEqual(self.client.get("/api/v1/leads").json()["total"], 0)
        self.assertEqual(self.client.get("/api/v1/stats").json()["total_businesses"], 0)

    def test_canonical_identity_conflict_never_overwrites(self):
        first = self.client.post("/api/v1/research-candidates", json=self.record).json()
        conflict = {**self.record, "name": "  FIXTURE   WORKSHOP ", "observation": "A different observation requiring explicit review."}
        self.assertEqual(self.client.post("/api/v1/research-candidates", json=conflict).status_code, 409)
        self.assertEqual(self.client.get("/api/v1/research-candidates").json()["candidates"], [first])
        different_location = {**self.record, "location": "Another Fixture City"}
        self.assertEqual(self.client.post("/api/v1/research-candidates", json=different_location).status_code, 201)
        self.assertEqual(self.client.get("/api/v1/research-candidates").json()["total"], 2)

    def test_missing_review_observation_and_forbidden_score_or_personal_contact(self):
        invalid_records = [
            {**self.record, "reviewed_public_business_record": False},
            {**self.record, "reviewed_public_business_record": "true"},
            {**self.record, "observation": " "},
            {**self.record, "observed_on": "2999-01-01"},
            {**self.record, "observed_on": "not-a-date"},
            {**self.record, "lead_score": 99},
            {**self.record, "email": "personal@example.com"},
            {**self.record, "phone": "+15550100"},
        ]
        for record in invalid_records:
            with self.subTest(record=record):
                self.assertEqual(self.client.post("/api/v1/research-candidates", json=record).status_code, 422)
        self.assertEqual(self.client.get("/api/v1/research-candidates").json()["total"], 0)

    def test_reject_unsafe_links_without_fetching_them(self):
        urls = [
            "file:///etc/passwd", "javascript:alert(1)", "http://localhost:8000/",
            "http://127.0.0.1/", "https://192.168.1.10/", "https://[::1]/",
            "https://foo.local/path", "https://x.internal/path", "https://user:pass@workshop.example/",
            "https://workshop.example/path?token=fixture", "https://workshop.example/#fragment",
            "https://workshop.example:8000/path", "https://workshop.example\\@other.example/path"
        ]
        for url in urls:
            for field in ("source_url", "contact_page_url"):
                with self.subTest(url=url, field=field):
                    self.assertEqual(self.client.post("/api/v1/research-candidates", json={**self.record, field: url}).status_code, 422)
        self.assertEqual(self.client.get("/api/v1/research-candidates").json()["total"], 0)

    def test_clean_normalized_link_and_optional_contact_page_persist_after_reopen(self):
        data = {**self.record, "source_url": "HTTPS://WORKSHOP.EXAMPLE:443/services", "contact_page_url": None}
        response = self.client.post("/api/v1/research-candidates", json=data)
        self.assertEqual(response.status_code, 201, response.text)
        first = response.json()
        self.assertEqual(first["source_url"], "https://workshop.example/services")
        self.assertIsNone(first["contact_page_url"])
        # Reopen the actual database to confirm this is not an in-memory list.
        db.close()
        db.init()
        self.assertEqual(self.client.get("/api/v1/research-candidates").json()["candidates"], [first])
        self.assertEqual(self.client.get("/api/v1/research-candidates?limit=0").status_code, 422)
        self.assertEqual(self.client.get("/api/v1/research-candidates?limit=501").status_code, 422)

    def test_research_routes_reject_remote_peer_host_and_nonlocal_browser_origin(self):
        path = "/api/v1/research-candidates"
        for headers in [
            {"origin": "https://external.example"},
            {"origin": "null"},
            {"host": "external.example"},
        ]:
            with self.subTest(headers=headers):
                self.assertEqual(self.client.get(path, headers=headers).status_code, 403)
                self.assertEqual(self.client.post(path, headers=headers, json=self.record).status_code, 403)
        remote = TestClient(app, base_url="http://127.0.0.1:8000", client=("192.0.2.10", 50000))
        self.assertEqual(remote.get(path).status_code, 403)
        self.assertEqual(remote.post(path, json=self.record).status_code, 403)
        self.assertEqual(self.client.get(path).json()["total"], 0)

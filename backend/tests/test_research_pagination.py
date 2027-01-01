"""Actual local manual-evidence API/SQLite pagination on fictional organizations."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from uuid import UUID

from fastapi.testclient import TestClient
from app.main import app
from app.services.database import db


PATH = '/api/v1/research-candidates'
STAMP = '2026-02-03T12:00:00+00:00'
OLDER = '2026-02-02T12:00:00+00:00'
NEWER = '2026-02-04T12:00:00+00:00'


def record(n):
    return {
        'name': f'Fictional Workshop {n}', 'location': 'Fictional City', 'category': 'fictional',
        'source_url': 'https://workshop.example/evidence', 'observed_on': '2026-01-02',
        'observation': 'A fabricated observation for local pagination testing.',
        'proposed_service': 'Fictional proposed improvement in a synthetic fixture.',
        'benefit_hypothesis': 'A hypothetical benefit in a fully fictional organization.',
        'contact_page_url': None, 'reviewed_public_business_record': True,
    }


def order(rows):
    return sorted(rows, key=lambda row: (row['created_at'], row['id']), reverse=True)


class ResearchPaginationTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        p = patch('app.services.database.DB_PATH', Path(folder.name) / 'fixture.sqlite')
        p.start()
        self.addCleanup(p.stop)
        self.client = TestClient(app, base_url='http://127.0.0.1:8000', client=('127.0.0.1', 50000))
        self.client.__enter__()
        self.addCleanup(db.close)
        self.addCleanup(self.client.__exit__, None, None, None)

    def seed(self, count=533):
        rows = []
        for n in range(count):
            # Equal timestamps across many boundaries, deterministic UUID order.
            at = STAMP if n < 501 else OLDER
            with patch.object(db, '_now', return_value=at), patch.object(db, '_new_id', return_value=str(UUID(int=2*n+2))):
                row, inserted = db.create_research_candidate(record(n))
            self.assertTrue(inserted)
            rows.append(row)
        return order(rows)

    def get(self, limit=None, cursor=None):
        params = {}
        if limit is not None:
            params['limit'] = limit
        if cursor is not None:
            params['cursor'] = cursor
        response = self.client.get(PATH, params=params)
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def post(self, n, stamp, ident):
        with patch.object(db, '_now', return_value=stamp), patch.object(db, '_new_id', return_value=str(UUID(int=ident))):
            r = self.client.post(PATH, json=record(n))
        self.assertEqual(r.status_code, 201, r.text)
        return r.json()

    def test_default_first_page_and_largest_page_retrieve_all_533(self):
        expected = self.seed()
        first = self.get()
        self.assertEqual(first['total'], 533)
        self.assertEqual(first['candidates'], expected[:100])
        self.assertEqual(first['next_cursor'], expected[99]['id'])
        for limit in (1, 100, 500):
            all_rows = []
            cursor = None
            while True:
                page = self.get(limit, cursor)
                self.assertEqual(page['total'], 533)
                self.assertLessEqual(len(page['candidates']), limit)
                all_rows.extend(page['candidates'])
                cursor = page['next_cursor']
                if cursor is None:
                    break
                self.assertEqual(cursor, page['candidates'][-1]['id'])
                self.assertLess(len(all_rows), 533)
            self.assertEqual(all_rows, expected)
            self.assertEqual(len({row['id'] for row in all_rows}), 533)
        self.assertEqual(self.client.get('/api/v1/leads').json()['total'], 0)

    def test_insert_between_pages_and_edit_revision_preserve_original_order(self):
        expected = self.seed()
        first = self.get(100)
        cursor_row = first['candidates'][-1]
        self.assertEqual(cursor_row, expected[99])
        # New entries on both sides of the cursor, including its equal-time tie group.
        top = self.post(10000, NEWER, 10000)
        after = self.post(10001, STAMP, UUID(cursor_row['id']).int - 1)
        before = self.post(10002, STAMP, UUID(cursor_row['id']).int + 1)
        older = self.post(10003, OLDER, 20000)
        edited = expected[110]
        n = int(edited['name'].split()[-1])
        changed = {**record(n), 'observation': 'A corrected fictional observation after loading a page.', 'expected_revision': 1}
        r = self.client.put(f"{PATH}/{edited['id']}", json=changed)
        self.assertEqual(r.status_code, 200, r.text)
        revision = r.json()
        self.assertEqual(revision['created_at'], edited['created_at'])
        self.assertEqual(revision['revision'], 2)
        # Also correct the cursor record; an updated revision cannot invalidate it.
        cursor_n = int(cursor_row['name'].split()[-1])
        r = self.client.put(f"{PATH}/{cursor_row['id']}", json={**record(cursor_n), 'observation': 'A corrected cursor row with the same immutable creation key.', 'expected_revision': 1})
        self.assertEqual(r.status_code, 200, r.text)
        cursor_revision = r.json()
        self.assertEqual(cursor_revision['created_at'], cursor_row['created_at'])
        all_remaining = []
        cursor = first['next_cursor']
        while cursor:
            page = self.get(100, cursor)
            self.assertEqual(page['total'], 537)
            all_remaining.extend(page['candidates'])
            cursor = page['next_cursor']
        expected_remaining = order([revision if x['id'] == edited['id'] else x for x in expected[100:]] + [after, older])
        self.assertEqual(all_remaining, expected_remaining)
        original_ids = {x['id'] for x in expected}
        seen = [x['id'] for x in first['candidates'] + all_remaining]
        self.assertEqual(len(seen), len(set(seen)))
        self.assertTrue(original_ids.issubset(seen))
        self.assertNotIn(top['id'], seen)
        self.assertNotIn(before['id'], seen)
        # Explicit first-page refresh makes newly inserted earlier records visible.
        refreshed = self.get(500)
        self.assertEqual(refreshed['total'], 537)
        self.assertIn(top, refreshed['candidates'])
        self.assertIn(before, refreshed['candidates'])
        self.assertIn(cursor_revision, refreshed['candidates'])
        self.assertIn(revision, refreshed['candidates'])

    def test_empty_final_and_invalid_cursors_have_accurate_total(self):
        self.assertEqual(self.get(), {'total': 0, 'candidates': [], 'next_cursor': None})
        self.assertEqual(self.client.get(PATH, params={'cursor': 'bogus'}).status_code, 422)
        self.assertEqual(self.client.get(PATH, params={'cursor': str(UUID(int=99))}).status_code, 404)
        expected = self.seed(7)
        self.assertEqual(self.get(7), {'total': 7, 'candidates': expected, 'next_cursor': None})
        self.assertEqual(self.get(7, expected[-1]['id']), {'total': 7, 'candidates': [], 'next_cursor': None})
        for limit in (0, 501):
            self.assertEqual(self.client.get(PATH, params={'limit': limit}).status_code, 422)
        self.assertEqual(self.client.get(PATH, params={'cursor': expected[0]['id']}, headers={'Origin': 'https://fictional.example'}).status_code, 403)

    def test_restart_migration_and_read_only_cursor_does_not_mutate_records(self):
        expected = self.seed(503)
        first = self.get(500)
        before = [tuple(row) for row in db.conn.execute('SELECT * FROM manual_research_candidates ORDER BY id')]
        db.close()
        db.init()
        tail = self.get(500, first['next_cursor'])
        self.assertEqual(tail['candidates'], expected[500:])
        self.assertIsNone(tail['next_cursor'])
        after = [tuple(row) for row in db.conn.execute('SELECT * FROM manual_research_candidates ORDER BY id')]
        self.assertEqual(before, after)
        names = {row['name'] for row in db.conn.execute('PRAGMA index_list(manual_research_candidates)')}
        self.assertIn('idx_manual_research_created_id', names)


if __name__ == '__main__':
    unittest.main()

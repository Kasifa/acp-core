"""Recovery, authorization changes and local-only boundaries."""

import json
import sqlite3
import unittest
from http.client import HTTPConnection
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from acp_core.store import Store
from acp_core.workflow import Problem
from tests.test_http import DELIVERY, HTTPCase


class StoreTests(unittest.TestCase):
    def setUp(self):
        self.path = Path(self.enterContext(TemporaryDirectory())) / "workspace.db"
        self.store = Store(self.path)
        self.person = self.store.add_member("requester")
        self.maker = self.store.add_member("maker", skills=["python"])
        self.other = self.store.add_member("other", skills=["python"])
        self.payload = {"title": "Review this module", "skills": ["Python"]}

    def test_recommendation_is_nonbinding_and_balances_active_work(self):
        task = self.store.write(self.person, "a", None, self.payload)
        self.assertEqual(task["suggested"], "maker")
        self.assertIsNone(task["owner"])
        self.store.write(self.maker, "b", task["id"], {"action": "claim", "revision": 1})
        second = self.store.write(self.person, "c", None, self.payload)
        self.assertEqual(second["suggested"], "other")
        third = self.store.write(self.person, "d", None, {"title": "No match", "repo": "other-project"})
        self.assertIsNone(third["suggested"])

    def test_restart_and_member_rotation_keep_receipts(self):
        task = self.store.write(self.person, "retry", None, self.payload)
        reopened = Store(self.path)
        new_token = reopened.rotate("requester")
        with self.assertRaises(Problem):
            reopened.read(self.person, "me")
        self.assertEqual(reopened.write(new_token, "retry", None, self.payload), task)
        self.assertEqual(len(reopened.read(new_token, "tasks")["tasks"]), 1)

    def test_failed_receipt_rolls_back_task_and_history(self):
        with self.store.transaction(write=True) as db:
            db.execute(
                "CREATE TRIGGER refuse BEFORE INSERT ON receipts BEGIN SELECT RAISE(ABORT, 'test'); END;"
            )
        with self.assertRaises(sqlite3.IntegrityError):
            self.store.write(self.person, "a", None, self.payload)
        self.assertEqual(self.store.read(self.person, "tasks"), {"tasks": []})
        with self.store.transaction(write=True) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM history").fetchone()[0], 0)
            db.execute("DROP TRIGGER refuse")
        task = self.store.write(self.person, "a", None, self.payload)
        self.assertEqual(task["revision"], 1)


class AccessTests(HTTPCase):
    def grant(self):
        task = self.act("maker", self.create(mode="agent"), "claim")
        issued = self.act("maker", task, "delegate", key="delegation")
        self.tokens["worker"] = issued["token"]
        return task, issued

    def test_replay_does_not_resurrect_revoked_or_expired_tokens(self):
        task, issued = self.grant()
        self.assertEqual(self.act("maker", task, "delegate", key="delegation"), issued)
        with patch("acp_core.store.time.time", return_value=4102444800):
            self.request("worker", "/api/me", expected=(401,))
            self.act("maker", task, "delegate", key="delegation", expected=(409,))
        self.tokens["maker"] = self.server.store.rotate("maker")
        self.request("worker", "/api/me", expected=(401,))
        self.act("maker", task, "delegate", key="delegation", expected=(409,))
        self.assertNotIn(issued["token"].encode(), self.db.read_bytes())

    def test_return_for_changes_requires_fresh_delegation(self):
        _, task = self.grant()
        task = self.act("maker", task, "ask", note="What is the target?")
        task = self.act("requester", task, "answer", note="Plain text")
        task = self.act("worker", task, "deliver", **DELIVERY)
        task = self.act("reviewer", task, "revise", note="Add an empty case")
        self.request("worker", "/api/me", expected=(401,))
        self.assertNotIn("release", task["actions"])
        self.act("maker", task, "release", expected=(403,))
        self.act("maker", task, "delegate")

    def test_local_boundaries_and_invalid_body(self):
        for change, raw, status in (
            ({"Origin": "https://example.invalid"}, b"{}", 403),
            ({"Host": "example.invalid"}, b"{}", 403),
            ({"Content-Type": "text/plain"}, b"{}", 415),
            ({}, b'{"title":"one","title":"two"}', 422),
            ({}, b'{"title":NaN}', 400),
            ({}, b"[" * 2000, 400),
            ({}, b"x" * 65537, 413),
        ):
            with self.subTest(change=change, length=len(raw)):
                headers = {
                    "Content-Type": "application/json",
                    "Authorization": "Bearer " + self.tokens["maker"],
                    "Idempotency-Key": "input",
                    **change,
                }
                conn = HTTPConnection("127.0.0.1", self.server.server_port, timeout=5)
                try:
                    conn.request("POST", "/api/tasks", raw, headers)
                    response = conn.getresponse()
                    self.assertEqual(response.status, status)
                    self.assertIn("error", json.loads(response.read()))
                finally:
                    conn.close()

    def test_board_assets_are_local_and_no_store(self):
        for path in ("/", "/static/app.js", "/static/style.css", "/static/mark.svg"):
            conn = HTTPConnection("127.0.0.1", self.server.server_port, timeout=5)
            try:
                conn.request("GET", path)
                response = conn.getresponse()
                self.assertEqual(response.status, 200)
                self.assertEqual(response.getheader("Cache-Control"), "no-store")
                self.assertIn("frame-ancestors 'none'", response.getheader("Content-Security-Policy"))
                self.assertNotIn(self.server.demo_key.encode(), response.read())
            finally:
                conn.close()

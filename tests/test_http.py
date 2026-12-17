"""Exercise the public API with independent loopback connections and disposable storage."""

import json
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPConnection
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from acp_core.server import make_server

DELIVERY = {
    "result": "Added a line counter to the text editor.",
    "verification": "Checked empty input, one line and a trailing newline.",
    "evidence": ["https://example.invalid/checks/42"],
}
DENIED = (401, 403, 404)


class HTTPCase(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(TemporaryDirectory())
        self.db = Path(directory) / "test.sqlite3"
        self.server = self.start_server(demo=True)
        self.tokens = {"demo": self.server.demo_key}
        people = self.request("demo", "/api/demo")["tokens"]
        self.assertEqual(set(people), {"requester", "maker", "reviewer"})
        self.tokens.update(people)

    def start_server(self, *, demo):
        server = make_server(self.db, port=0, demo=demo)
        self.addCleanup(server.server_close)
        thread = threading.Thread(
            target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True
        )
        thread.start()
        self.addCleanup(thread.join, 5)
        self.addCleanup(server.shutdown)
        return server

    def request(self, actor, path, data=None, *, key=None, expected=(200,), server=None):
        headers = {}
        if actor is not None:
            headers["Authorization"] = "Bearer " + self.tokens[actor]
        body = None
        if data is not None:
            headers["Content-Type"] = "application/json"
            if key != "":
                headers["Idempotency-Key"] = key if key is not None else uuid4().hex
            body = json.dumps(data).encode()
        conn = HTTPConnection("127.0.0.1", (server or self.server).server_port, timeout=5)
        try:
            conn.request("POST" if body is not None else "GET", path, body, headers)
            response = conn.getresponse()
            self.assertIn(response.status, expected, f"{actor} requesting {path}")
            value = json.loads(response.read())
            self.assertIsInstance(value, dict)
            if response.status >= 400:
                self.assertIsInstance(value["error"], str)
                self.assertTrue(value["error"].strip())
            return value
        finally:
            conn.close()

    def create(self, actor="requester", *, key=None, **fields):
        data = {"title": "Count lines in the editor", **fields}
        return self.request(actor, "/api/tasks", data, key=key, expected=(201,))

    def detail(self, actor, task, **options):
        return self.request(actor, f"/api/tasks/{task['id']}", **options)

    def act(self, actor, task, action, *, expected=(200,), key=None, **fields):
        return self.request(
            actor,
            f"/api/tasks/{task['id']}/actions",
            {"action": action, "revision": task["revision"], **fields},
            key=key,
            expected=expected,
        )


class HTTPTests(HTTPCase):
    def test_demo_key_is_distinct_from_member_credentials(self):
        for path in ("/api/me", "/api/tasks", "/api/demo"):
            self.request(None, path, expected=(401, 403))
        self.request("maker", "/api/demo", expected=DENIED)
        self.tokens["invalid"] = uuid4().hex
        self.request("invalid", "/api/tasks", expected=(401, 403))
        for actor, role in (("reviewer", "reviewer"), ("maker", "member")):
            me = self.request(actor, "/api/me")
            self.assertEqual((me["id"], me["role"], me["task_id"]), (actor, role, None))
        other = self.start_server(demo=False)
        self.request("demo", "/api/demo", server=other, expected=DENIED)

    def test_human_review_and_acceptance_are_separate(self):
        task = self.create(repo="sample", skills=["python"])
        self.assertEqual((task["mode"], task["state"], task["revision"]), ("human", "submitted", 1))
        self.assertIsNone(task["owner"])
        self.assertIn("claim", self.detail("maker", task)["actions"])
        task = self.act("maker", task, "claim")
        self.assertEqual((task["owner"], task["state"]), ("maker", "working"))
        self.assertNotIn("delegate", task["actions"])
        task = self.act("maker", task, "ask", note="How should an empty file be counted?")
        self.assertEqual(task["state"], "input-required")
        self.act("maker", task, "answer", note="One", expected=(403,))
        task = self.act("requester", task, "answer", note="Zero lines")
        self.assertEqual(task["state"], "working")
        task = self.act("maker", task, "deliver", **DELIVERY)
        self.assertEqual(task["state"], "auth-required")
        self.assertEqual(task["delivery"], DELIVERY)
        self.act("maker", task, "approve", expected=(403,))
        task = self.act("reviewer", task, "revise", note="Also cover mixed line endings.")
        self.assertIsNone(task["delivery"])
        self.assertEqual(task["state"], "working")
        revised = {**DELIVERY, "verification": "All four cases passed, including mixed endings."}
        task = self.act("maker", task, "deliver", **revised)
        task = self.act("reviewer", task, "approve")
        self.assertEqual(task["state"], "completed")
        self.assertFalse(task["accepted"])
        self.act("reviewer", task, "accept", expected=(403,))
        task = self.act("requester", task, "accept")
        self.assertTrue(task["accepted"])
        self.assertEqual(task["delivery"], revised)
        self.assertEqual(
            [event["action"] for event in task["events"]],
            ["create", "claim", "ask", "answer", "deliver", "revise", "deliver", "approve", "accept"],
        )
        self.assertEqual([e["revision"] for e in task["events"]], list(range(1, 10)))

    def test_reviewer_must_be_independent(self):
        for creator, owner in (("reviewer", "maker"), ("requester", "reviewer")):
            with self.subTest(creator=creator, owner=owner):
                task = self.act(owner, self.create(creator), "claim")
                task = self.act(owner, task, "deliver", **DELIVERY)
                self.assertNotIn("approve", self.detail("reviewer", task)["actions"])
                self.act("reviewer", task, "approve", expected=(403,))

    def test_agent_token_is_rotated_scoped_and_absent_from_task_history(self):
        other = self.create()
        task = self.act("maker", self.create(mode="agent"), "claim")
        self.act("requester", task, "delegate", expected=(403,))
        self.act("maker", task, "deliver", expected=(403,), **DELIVERY)
        first = self.act("maker", task, "delegate")
        self.tokens["old"] = first["token"]
        second = self.act("maker", first, "delegate")
        self.tokens["agent"] = second["token"]
        self.assertTrue(self.tokens["agent"] and self.tokens["old"] != self.tokens["agent"])
        self.request("old", "/api/me", expected=DENIED)
        me = self.request("agent", "/api/me")
        self.assertEqual((me["role"], me["task_id"]), ("agent", task["id"]))
        self.detail("agent", other, expected=DENIED)
        self.act("agent", other, "claim", expected=DENIED)
        self.request("agent", "/api/tasks", {"title": "Another task"}, expected=DENIED)
        visible = self.request("agent", "/api/tasks")["tasks"]
        self.assertEqual([item["id"] for item in visible], [task["id"]])
        task = self.act("agent", second, "deliver", **DELIVERY)
        self.assertEqual(task["state"], "auth-required")
        self.assertEqual(task["events"][-1]["actor"], "agent")
        self.act("agent", task, "approve", expected=DENIED)
        history = json.dumps(self.detail("maker", task))
        for who in ("old", "agent"):
            self.assertFalse(self.tokens[who] in history, "Leaked a delegation token into task history")
        task = self.act("reviewer", task, "approve")
        self.assertTrue(self.act("requester", task, "accept")["accepted"])

    def test_replay_after_progress_and_conflicting_reuse(self):
        create_key, claim_key = uuid4().hex, uuid4().hex
        initial = self.create(key=create_key)
        claimed = self.act("maker", initial, "claim", key=claim_key)
        waiting = self.act("maker", claimed, "ask", note="Count blank lines?")
        self.assertEqual(self.create(key=create_key), initial)
        self.assertEqual(self.act("maker", initial, "claim", key=claim_key), claimed)
        self.request("requester", "/api/tasks", {"title": "Different"}, key=create_key, expected=(409,))
        self.act("maker", claimed, "ask", note="Different", expected=(409,))
        self.assertEqual(self.detail("maker", waiting), waiting)

    def test_simultaneous_claims_have_one_winner(self):
        task = self.create()
        ready = threading.Barrier(2, timeout=5)

        def compete(actor):
            ready.wait()
            return self.act(actor, task, "claim", expected=(200, 409))

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(compete, ("maker", "reviewer")))
        winners = [result["owner"] for result in results if "error" not in result]
        current = self.detail("requester", task)
        self.assertEqual(winners, [current["owner"]])
        self.assertEqual([e["action"] for e in current["events"]], ["create", "claim"])

    def test_release_and_terminal_actions(self):
        task = self.act("maker", self.create(), "claim")
        released = self.act("maker", task, "release")
        self.assertEqual((released["state"], released["owner"]), ("submitted", None))
        cases = (
            ("reviewer", released, "reject", "rejected"),
            ("requester", self.create(), "cancel", "canceled"),
            ("maker", self.act("maker", self.create(), "claim"), "fail", "failed"),
        )
        for actor, task, action, state in cases:
            with self.subTest(action=action):
                closed = self.act(actor, task, action, note="The sample file is unavailable.")
                self.assertEqual(closed["state"], state)
                self.assertNotIn("claim", self.detail("maker", closed)["actions"])

    def test_invalid_writes_leave_task_unchanged(self):
        self.request("maker", "/api/tasks/T-999999", expected=(404,))
        for key in ("", "x" * 129):
            self.request("maker", "/api/tasks", {"title": "Check key"}, key=key, expected=(422,))
        self.request("maker", "/api/tasks", {"title": "   "}, expected=(422,))
        task = self.act("maker", self.create(), "claim")
        self.act("maker", task, "ask", note=" ", expected=(422,))
        self.act("maker", task, "deliver", **{**DELIVERY, "evidence": []}, expected=(422,))
        self.assertEqual(self.detail("maker", task), task)


if __name__ == "__main__":
    unittest.main()

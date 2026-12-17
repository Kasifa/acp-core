"""One local team per file. Commit the change, event and retry receipt together."""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import secrets
import sqlite3
import time
from collections import Counter
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

from .workflow import ACTIVE, Problem, Record, allowed, line, submission, suggest, tags, transition

SCHEMA = """
CREATE TABLE IF NOT EXISTS members (
  name TEXT PRIMARY KEY, fingerprint TEXT UNIQUE NOT NULL, profile TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS tasks (
  id TEXT PRIMARY KEY, snapshot TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS grants (
  task TEXT PRIMARY KEY REFERENCES tasks(id),
  fingerprint TEXT UNIQUE NOT NULL, expires INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS history (
  seq INTEGER PRIMARY KEY, task TEXT NOT NULL REFERENCES tasks(id),
  revision INTEGER NOT NULL, event TEXT NOT NULL,
  UNIQUE (task, revision)
);
CREATE TABLE IF NOT EXISTS receipts (
  principal TEXT NOT NULL, request_key TEXT NOT NULL, digest TEXT NOT NULL,
  snapshot TEXT NOT NULL, PRIMARY KEY(principal, request_key)
);
"""


def fingerprint(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def agent_token(owner_token: str, task_id: str, revision: int, key: str) -> str:
    # Enable safe replay without storing a recoverable agent secret.
    context = f"acp-grant-v1|{task_id}|{revision}|{key}".encode()
    return hmac.new(owner_token.encode(), context, "sha256").hexdigest()


def _authenticate(db: sqlite3.Connection, token: str) -> Record:
    digest = fingerprint(token)
    row = db.execute("SELECT profile FROM members WHERE fingerprint = ?", (digest,)).fetchone()
    if row:
        return json.loads(row[0])
    row = db.execute(
        "SELECT task FROM grants WHERE fingerprint = ? AND expires > ?", (digest, int(time.time()))
    ).fetchone()
    if row:
        return {"id": "agent", "role": "agent", "skills": [], "repos": [], "task_id": row[0]}
    raise Problem(401, "Invalid or expired credential")


def _visible(actor: Record, task_id: str | None) -> None:
    if actor["role"] == "agent" and task_id != actor["task_id"]:
        raise Problem(403, "Outside the delegation")


def _view(db: sqlite3.Connection, task: Record, actor: Record) -> Record:
    events = db.execute(
        "SELECT event FROM history WHERE task = ? AND revision <= ? ORDER BY revision",
        (task["id"], task["revision"]),
    )
    result = {**task, "events": [json.loads(row[0]) for row in events]}
    result["actions"] = allowed(result, actor)
    return result


def _task(db: sqlite3.Connection, task_id: str) -> Record:
    row = db.execute("SELECT snapshot FROM tasks WHERE id = ?", (task_id,)).fetchone()
    if not row:
        raise Problem(404, "Task not found")
    return json.loads(row[0])


def _create(db: sqlite3.Connection, actor: Record, data: Record) -> Record:
    count = db.execute("SELECT count(*) FROM tasks").fetchone()[0]
    task = {
        **data,
        "id": f"T-{count + 1:03d}",
        "creator": actor["id"],
        "owner": None,
        "state": "submitted",
        "revision": 0,
        "delivery": None,
        "accepted": False,
    }
    people = [json.loads(row[0]) for row in db.execute("SELECT profile FROM members")]
    tasks = (json.loads(row[0]) for row in db.execute("SELECT snapshot FROM tasks"))
    loads = Counter(t["owner"] for t in tasks if t["state"] in ACTIVE)
    task["suggested"] = suggest(task, people, loads)
    return task


class Store:
    def __init__(self, path: Path):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        if path.is_symlink():
            raise Problem(422, "Use a private database file, not a symlink")
        if not path.exists():
            path.touch(mode=0o600, exist_ok=False)
        if os.name == "posix" and path.stat().st_mode & 0o077:
            raise Problem(422, "Restrict your database permissions to the owner before opening it")
        with self.transaction() as db:
            db.executescript(SCHEMA)

    @contextmanager
    def transaction(self, *, write: bool = False):
        db = sqlite3.connect(self.path, isolation_level=None, timeout=5)
        try:
            db.execute("PRAGMA foreign_keys = ON")
            db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            yield db
            db.commit()
        finally:
            db.close()

    def add_member(self, name: str, role="member", *, skills=(), repos=()) -> str:
        if not re.fullmatch("[a-z][a-z0-9_-]{0,31}", name) or name == "agent":
            raise Problem(422, "Choose a short lowercase handle other than agent")
        if role not in ("member", "reviewer"):
            raise Problem(422, "Unknown role")
        profile = {
            "id": name,
            "role": role,
            "skills": tags(list(skills)),
            "repos": [line(repo, 120) for repo in repos],
            "task_id": None,
        }
        token = secrets.token_urlsafe(32)
        with self.transaction(write=True) as db:
            if db.execute("SELECT 1 FROM members WHERE name = ?", (name,)).fetchone():
                raise Problem(409, "Member already exists")
            db.execute(
                "INSERT INTO members VALUES (?, ?, ?)", (name, fingerprint(token), json.dumps(profile))
            )
        return token

    def rotate(self, name: str) -> str:
        token = secrets.token_urlsafe(32)
        with self.transaction(write=True) as db:
            result = db.execute(
                "UPDATE members SET fingerprint=? WHERE name=?", (fingerprint(token), name)
            )
            if not result.rowcount:
                raise Problem(404, "Member not found")
            for task_id, snapshot in db.execute("SELECT id, snapshot FROM tasks").fetchall():
                if json.loads(snapshot)["owner"] == name:
                    db.execute("DELETE FROM grants WHERE task=?", (task_id,))
        return token

    def read(self, token: str, resource: str) -> Record:
        with self.transaction() as db:
            actor = _authenticate(db, token)
            if resource == "me":
                return actor
            if resource == "tasks":
                if actor["task_id"]:
                    items = [_task(db, actor["task_id"])]
                else:
                    items = [json.loads(row[0]) for row in db.execute("SELECT snapshot FROM tasks")]
                items.sort(key=lambda t: t["updated_at"], reverse=True)
                return {"tasks": [_view(db, item, actor) for item in items]}
            _visible(actor, resource)
            return _view(db, _task(db, resource), actor)

    def write(self, token: str, key: str, task_id: str | None, payload: Record) -> Record:
        with self.transaction(write=True) as db:
            actor = _authenticate(db, token)
            _visible(actor, task_id)
            if not re.fullmatch(r"[!-~]{1,128}", key):
                raise Problem(422, "Provide a printable Idempotency-Key, 1 to 128 characters")
            digest = fingerprint(json.dumps([task_id, payload], sort_keys=True))
            principal = (
                "agent:" + fingerprint(token) if actor["role"] == "agent" else "member:" + actor["id"]
            )
            identity = (principal, key)
            replay = db.execute(
                "SELECT digest, snapshot FROM receipts WHERE principal=? AND request_key=?", identity
            ).fetchone()
            if replay:
                if replay[0] != digest:
                    raise Problem(409, "This key already identifies a different command")
                result = _view(db, json.loads(replay[1]), actor)
                if payload.get("action") == "delegate":
                    grant = agent_token(token, result["id"], result["revision"], key)
                    if not db.execute(
                        "SELECT 1 FROM grants WHERE task=? AND fingerprint=? AND expires>?",
                        (task_id, fingerprint(grant), int(time.time())),
                    ).fetchone():
                        raise Problem(409, "The original delegation is no longer active")
                    result["token"] = grant
                return result

            if task_id is None:
                action, data = "create", submission(payload)
                task = _create(db, actor, data)
            else:
                task = _task(db, task_id)
                if type(payload.get("revision")) is not int:
                    raise Problem(422, "Integer revision required")
                if payload["revision"] != task["revision"]:
                    raise Problem(409, "Task changed. Refresh before submitting a new action")
                current = _view(db, task, actor)
                action, data = transition(current, actor, payload)
                task = {k: current[k] for k in task}

            task["revision"] += 1
            task["updated_at"] = datetime.now(UTC).isoformat(timespec="microseconds")
            event = {
                "action": action,
                "data": data,
                "actor": actor["id"],
                "revision": task["revision"],
                "at": task["updated_at"],
            }
            snapshot = json.dumps(task)
            if task_id is None:
                db.execute("INSERT INTO tasks VALUES (?, ?)", (task["id"], snapshot))
            else:
                db.execute("UPDATE tasks SET snapshot=? WHERE id=?", (snapshot, task_id))
            db.execute(
                "INSERT INTO history(task, revision, event) VALUES (?, ?, ?)",
                (task["id"], task["revision"], json.dumps(event)),
            )
            db.execute("INSERT INTO receipts VALUES (?, ?, ?, ?)", (*identity, digest, snapshot))
            result = _view(db, task, actor)
            if action == "delegate":
                grant = agent_token(token, task["id"], task["revision"], key)
                db.execute(
                    "INSERT OR REPLACE INTO grants VALUES (?, ?, ?)",
                    (task_id, fingerprint(grant), int(time.time()) + 1800),
                )
                result["token"] = grant
            elif action in {"release", "revise"} or task["state"] not in ACTIVE:
                db.execute("DELETE FROM grants WHERE task=?", (task_id,))
            return result

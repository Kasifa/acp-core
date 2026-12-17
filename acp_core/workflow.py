"""Pure workflow policy. HTTP requests, identities and storage stay outside this module."""

from __future__ import annotations

from typing import Any

ACTIVE = {"submitted", "working", "input-required", "auth-required"}
NOTES = {"ask", "answer", "revise", "fail", "reject", "cancel"}
Record = dict[str, Any]


class Problem(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


def check_fields(data: Record, *allowed: str) -> None:
    if data.keys() - set(allowed):
        raise Problem(422, "Unexpected field in request")


def line(value: object, limit: int, *, optional: bool = False) -> str:
    if not isinstance(value, str) or "\0" in value:
        raise Problem(422, "Expected text")
    if len(value) > limit or (not optional and not value.strip()):
        raise Problem(422, f"Expected {'0' if optional else '1'} to {limit} characters")
    return value.strip()


def tags(items: object) -> list[str]:
    if not isinstance(items, list) or len(items) > 12:
        raise Problem(422, "Supply at most 12 skills")
    return list(dict.fromkeys(line(item, 48).lower() for item in items))


def submission(payload: Record) -> Record:
    check_fields(payload, "title", "description", "skills", "repo", "mode")
    mode = payload.get("mode", "human")
    if mode not in ("human", "agent"):
        raise Problem(422, "Choose human or agent mode")
    return {
        "title": line(payload.get("title"), 160),
        "description": line(payload.get("description", ""), 8000, optional=True),
        "skills": tags(payload.get("skills", [])),
        "repo": line(payload.get("repo", ""), 120, optional=True),
        "mode": mode,
    }


def suggest(task: Record, people: list[Record], loads: dict[str, int]) -> str | None:
    """Prefer relevant skills and exact project experience. Break ties by load and id."""
    candidates = []
    for person in people:
        name = person["id"]
        if name == task["creator"] or person["role"] != "member":
            continue
        skills = len(set(task["skills"]).intersection(person["skills"]))
        affinity = bool(task["repo"] and task["repo"] in person["repos"])
        if skills or affinity:
            candidates.append((-(skills + 2 * affinity), loads.get(name, 0), name))
    return min(candidates)[2] if candidates else None


def allowed(task: Record, actor: Record) -> list[str]:
    state = task["state"]
    human = actor["role"] != "agent"
    owner = human and task["owner"] == actor["id"]
    creator = human and task["creator"] == actor["id"]
    reviewer = actor["role"] == "reviewer" and not (owner or creator)
    if not human and (actor["task_id"] != task["id"] or task["mode"] != "agent"):
        return []
    actions = []
    if state == "submitted" and human:
        actions.append("claim")
        if reviewer:
            actions.append("reject")
    if state == "working":
        if owner and task["mode"] == "agent":
            actions.append("delegate")
        if not human or owner:
            actions.append("ask")
        if not human or (owner and task["mode"] == "human"):
            actions.extend(["deliver", "fail"])
        # A revision is still active work, even after the prior delivery was superseded.
        if owner and all(e["action"] != "deliver" for e in task["events"]):
            actions.append("release")
    if state == "input-required" and creator:
        actions.append("answer")
    if state == "auth-required" and reviewer:
        actions.extend(["approve", "revise"])
    if state == "completed" and creator and not task["accepted"]:
        actions.append("accept")
    if state in ACTIVE and creator:
        actions.append("cancel")
    return actions


def transition(task: Record, actor: Record, payload: Record) -> tuple[str, Record]:
    """Apply exactly one permitted change and return only its public event data."""
    action = payload.get("action")
    if not isinstance(action, str):
        raise Problem(422, "An action is required")
    if action not in allowed(task, actor):
        raise Problem(403, "This action is unavailable for the current role and state")

    data = {}
    if action in NOTES:
        data["note"] = line(payload.get("note"), 2000)
    elif action == "deliver":
        refs = payload.get("evidence")
        if not isinstance(refs, list) or not 1 <= len(refs) <= 10:
            raise Problem(422, "Include 1 to 10 evidence references")
        data = {
            "result": line(payload.get("result"), 2000),
            "verification": line(payload.get("verification"), 2000),
            "evidence": [line(ref, 500) for ref in refs],
        }
    check_fields(payload, "action", "revision", *data)

    if action == "claim":
        task["owner"] = actor["id"]
    elif action == "release":
        task["owner"] = None
    elif action == "deliver":
        task["delivery"] = data
    elif action == "revise":
        task["delivery"] = None
    elif action == "accept":
        task["accepted"] = True

    task["state"] = {
        "claim": "working",
        "ask": "input-required",
        "answer": "working",
        "deliver": "auth-required",
        "approve": "completed",
        "revise": "working",
        "release": "submitted",
        "reject": "rejected",
        "cancel": "canceled",
        "fail": "failed",
        "accept": "completed",
        "delegate": "working",
    }[action]
    return action, data

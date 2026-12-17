"""Review release notes locally or deliver one report with a delegated token."""

import argparse
import getpass
import hashlib
import http.client
import json
import re
import sys
import warnings

HEADINGS = ("Added", "Fixed", "Known issues")
TITLE = "Check release notes"
PLACEHOLDER = re.compile(r"\b(?:TODO|TBD|FIXME)\b", re.IGNORECASE)


class WorkerError(Exception):
    """Only fixed, safe-to-print messages belong here."""


def check_notes(text: str) -> dict:
    """Check a small line-oriented format without evaluating any Markdown."""
    if len(text) > 8000:
        raise WorkerError("The description exceeds 8,000 characters.")

    text = text.strip()  # Match the API when checking pasted text offline.
    headings = {}
    counts = dict.fromkeys(HEADINGS, 0)
    entries = {}
    findings = []
    section = None
    for number, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if not line:
            continue
        if line.startswith("## "):
            section = line[3:].strip()
            if section not in counts:
                findings.append(f"Line {number} has an unknown heading.")
                section = None
            elif section in headings:
                findings.append(f"Line {number} repeats the heading on line {headings[section]}.")
            else:
                headings[section] = number
            continue

        if section is None:
            findings.append(f"Line {number} needs a recognized section heading above it.")
            continue
        if not line.startswith("- "):
            findings.append(f"Line {number} needs a dash, a space and a nonempty item.")
            continue

        counts[section] += 1
        item = " ".join(line[2:].split())
        key = (section, item.casefold())
        if key in entries:
            findings.append(f"Line {number} repeats the item on line {entries[key]}.")
        else:
            entries[key] = number
        if PLACEHOLDER.search(item):
            findings.append(f"Line {number} contains an unfinished marker.")

    for name in HEADINGS:
        if name not in headings:
            findings.append(f"The {name} section is missing.")
        elif not counts[name]:
            findings.append(f"The {name} section on line {headings[name]} is empty.")

    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
    status = "Needs edits" if findings else "Passed"
    total = sum(counts.values())
    items = "item" if total == 1 else "items"
    issues = "issue" if len(findings) == 1 else "issues"
    return {
        "result": f"{status}. Checked {total} list {items} and found {len(findings)} {issues}.",
        "verification": (
            "Checked required sections, bullet format, duplicate entries and unfinished markers. "
            "Evidence includes up to eight findings. "
            "Run python examples/check_notes.py --offline with the exact description on standard input."
        ),
        "evidence": [
            f"SHA-256  {digest}",
            "Items per section  " + ", ".join(f"{name} ({counts[name]})" for name in HEADINGS),
            *findings[:8],
        ],
    }


def read_token() -> str:
    if sys.stdin.isatty():
        # Refuse getpass's visible fallback on terminals that cannot disable echo.
        with warnings.catch_warnings():
            warnings.simplefilter("error", getpass.GetPassWarning)
            token = getpass.getpass("Delegated task token (hidden) > ")
    else:
        token = sys.stdin.readline(4098).rstrip("\r\n")
    if not re.fullmatch(r"[!-~]{1,4096}", token):
        raise WorkerError("Expected one delegated token.")
    return token


def request(port: int, token: str, path: str, action: dict | None = None) -> dict:
    # Direct connection only. No proxy discovery, redirects or URLs from the task.
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    headers = {"Authorization": f"Bearer {token}"}
    body = None
    if action is not None:
        body = json.dumps(action, sort_keys=True).encode("utf-8")
        headers["Content-Type"] = "application/json"
        headers["Idempotency-Key"] = hashlib.sha256(path.encode() + body).hexdigest()
    try:
        conn.request("POST" if action is not None else "GET", path, body, headers)
        response = conn.getresponse()
        if response.status != 200:
            raise WorkerError(f"HTTP {response.status}. Check the token and refresh the task.")
        raw = response.read(1_000_001)
        if len(raw) > 1_000_000:
            raise WorkerError("Task response is too large.")
        data = json.loads(raw)
        if not isinstance(data, dict):
            raise WorkerError("Unexpected response from the local server.")
        return data
    finally:
        conn.close()


def deliver(port: int, token: str) -> dict:
    if not 1 <= port <= 65535:
        raise WorkerError("Use the listening port printed by the local server.")
    identity = request(port, token, "/api/me")
    task_id = identity.get("task_id")
    if (
        identity.get("role") != "agent"
        or not isinstance(task_id, str)
        or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", task_id)
    ):
        raise WorkerError("A task-scoped agent token is required.")

    path = f"/api/tasks/{task_id}"
    task = request(port, token, path)
    revision = task.get("revision")
    if (
        task.get("id") != task_id
        or task.get("mode") != "agent"
        or task.get("state") != "working"
        or type(revision) is not int
        or revision < 1
        or not isinstance(task.get("actions"), list)
        or "deliver" not in task["actions"]
        or not isinstance(task.get("description"), str)
        or not isinstance(task.get("title"), str)
        or task["title"].strip().casefold() != TITLE.casefold()
    ):
        raise WorkerError(f"Expected a working agent task titled '{TITLE}' ready for delivery.")

    report = check_notes(task["description"])
    action = {"revision": revision, "action": "deliver", **report}
    receipt = request(port, token, f"{path}/actions", action)
    if (
        receipt.get("id") != task_id
        or receipt.get("revision") != revision + 1
        or receipt.get("state") != "auth-required"
        or receipt.get("delivery") != report
    ):
        raise WorkerError("Unexpected receipt. Refresh the task before retrying.")
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--port", type=int, default=8765, help="Local ACP port (default 8765)")
    mode.add_argument("--offline", action="store_true", help="Read UTF-8 notes from stdin without ACP")
    args = parser.parse_args()
    try:
        if args.offline:
            report = check_notes(sys.stdin.buffer.read(32_001).decode("utf-8"))
        else:
            report = deliver(args.port, read_token())
            print("Delivered for independent review.", file=sys.stderr)
    except WorkerError as exc:
        print(exc, file=sys.stderr)
        return 1
    except (
        OSError,
        EOFError,
        ValueError,
        RecursionError,
        http.client.HTTPException,
        getpass.GetPassWarning,
    ):
        print(
            "Could not complete the check. Verify the input and task state before retrying.",
            file=sys.stderr,
        )
        return 1
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

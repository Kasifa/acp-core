"""Synthetic tasks go through the same transactions as interactive commands."""

import secrets

from .store import Store
from .workflow import Problem


def seed(store: Store) -> dict[str, str]:
    with store.transaction() as db:
        if db.execute("SELECT 1 FROM members LIMIT 1").fetchone():
            raise Problem(409, "A demo needs an empty workspace")
    tokens = {
        "requester": store.add_member("requester"),
        "maker": store.add_member("maker", skills=["python", "docs", "design"], repos=["sample"]),
        "reviewer": store.add_member("reviewer", "reviewer"),
    }

    def create(title, description, skill, mode="human"):
        return store.write(
            tokens["requester"],
            secrets.token_hex(),
            None,
            {
                "title": title,
                "description": description,
                "repo": "sample",
                "skills": [skill],
                "mode": mode,
            },
        )

    def step(task, person, action, **data):
        payload = {"action": action, "revision": task["revision"], **data}
        return store.write(tokens[person], secrets.token_hex(), task["id"], payload)

    task = create(
        "Write the first-run guide", "Show how to get from a clean checkout to a task.", "docs"
    )
    task = step(task, "maker", "claim")
    task = step(
        task,
        "maker",
        "deliver",
        result="Documented the three setup steps.",
        verification="Followed the guide with a fresh workspace.",
        evidence=["Demo fixture · quickstart walkthrough, steps 1–3"],
    )
    task = step(task, "reviewer", "approve")
    step(task, "requester", "accept")

    task = create("Design the empty state", "Give first-time visitors a clear next action.", "design")
    step(task, "maker", "claim")
    task = create("Choose a date format", "Make exported dates unambiguous across locales.", "python")
    task = step(task, "maker", "claim")
    step(task, "maker", "ask", note="Should the export include a time zone or just a calendar date?")

    task = create("Improve keyboard navigation", "Check focus order and the close shortcut.", "design")
    task = step(task, "maker", "claim")
    step(
        task,
        "maker",
        "deliver",
        result="The editor now returns focus to the selected item.",
        verification="Checked Tab, Shift+Tab and Escape with the keyboard.",
        evidence=["Demo fixture · keyboard checklist, rows 1–3"],
    )

    create("Draft the import guide", "Explain how to prepare a CSV file and preview a row.", "docs")
    create(
        "Check release notes",
        "## Added\n- Export results as CSV.\n\n## Fixed\n- Preserve blank columns.\n\n## Known issues\n- None.",
        "docs",
        "agent",
    )
    return tokens

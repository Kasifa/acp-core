# ACP Core

**[Download ACP Link with Core included](https://github.com/Kasifa/acp-link/releases/latest)** · [中文快速上手](https://github.com/Kasifa/acp-link/blob/main/QUICKSTART.md)

For a ready-to-use personal board, extract the package for your computer and open `acp-link` or `acp-link.exe`. Choose **Claim task → Run locally**. The app saves tasks on your computer and lets you switch roles for review and acceptance. Built-in checks work offline. [External coding agents](https://github.com/Kasifa/acp-link/blob/main/docs/coding.md) require a separate CLI and explicit confirmation.

**A local task board for people and agents.** A person claims the task. A person or a delegated agent submits the result, how it was checked and the evidence. An independent reviewer can request changes. The requester records final acceptance.

[中文指南](docs/zh-CN.md) · [Agent example](examples/README.md) · [HTTP API](docs/api.md) · [Security](SECURITY.md)

![A reviewer inspecting a synthetic task, verification steps and evidence on the ACP Core board](docs/board.png)

## Run the standalone Core server from source

Use Python 3.11 or later. From the root of your checkout, run the following command. The board and the example use only the standard library and the files in this repository.

```sh
python -m acp_core demo
```

Open the **private link** printed in the terminal. It grants access to all three demo roles. Use `--port 0` if the default port is busy. The demo uses a temporary SQLite file and synthetic tasks. Ctrl+C ends the session and removes the workspace.

1. Switch **Demo role** to **Maker**. Open **Check release notes**, claim it and select **Delegate to agent**.
2. In a second terminal, run `python examples/check_notes.py --port 8765`. Use the actual port shown on the board. Paste the task token at the hidden prompt.
3. Switch to **Reviewer**. Compare the submitted report with the [offline check](examples/README.md). Choose **Approve** or **Request changes**.
4. After approval, switch to **Requester** and select **Accept delivery**. The activity history shows who performed each step.

For a human-only walkthrough, use **Draft the import guide** and submit the delivery as Maker. Keep the reviewer independent of the requester and the owner.

## What the coordinator enforces

- **One owner.** Skill and repository matches suggest a member. Claiming uses the task revision to settle concurrent requests.
- **One task per grant.** The owner delegates explicitly. The agent can ask for input, deliver evidence or report failure. The owner retains responsibility.
- **Separate decisions.** Submitting a report, approving it and accepting it are distinct events. A revision request preserves prior evidence and invalidates the old grant.
- **Recoverable retries.** A SQLite transaction records the new task state, history and idempotency receipt together. A retry with the same key and payload returns the original result while authorized.

ACP stands for Agent Collaboration Platform here. This standalone implementation focuses on task coordination. The example agent checks Markdown deterministically. You can replace it with your own [HTTP client](docs/api.md). The server runs no model, shell command, repository operation, merge or deployment on behalf of a task.

## Keep a workspace

Use a private directory outside your checkout. Each member command prints a different personal credential once. Save it privately before continuing.

```sh
db="$HOME/.acp-core/team.sqlite3"
python -m acp_core member requester --db "$db"
python -m acp_core member maker --skill docs --repo sample --db "$db"
python -m acp_core member reviewer --role reviewer --db "$db"
python -m acp_core serve --db "$db"
```

Open the printed loopback address and sign in with a personal token. The board holds it in memory until sign-out or reload. Use the refresh button to pick up another client's changes. Add a second reviewer if the first will create or own tasks. To replace a lost token and invalidate that member's delegations, run `python -m acp_core rotate maker --db "$db"`.

This is an early, single-team local application. Every human member can read every task. The HTTP service binds to `127.0.0.1` only. Keep it off public networks. Read the [trust boundaries](SECURITY.md) before using persistent data.

## Development

```sh
python -m unittest discover -v
```

Tests start a loopback server and use disposable databases. The [workflow](acp_core/workflow.py) defines permissions and transitions, the [store](acp_core/store.py) owns transactions and the [HTTP server](acp_core/server.py) serves the [board](acp_core/static/). See [contributing](CONTRIBUTING.md) for checks and sample data guidance.

Licensed under [Apache-2.0](LICENSE).

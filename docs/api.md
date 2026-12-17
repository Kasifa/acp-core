# HTTP API

Use the exact loopback base URL printed by the server. Send `Authorization: Bearer <token>` on every API request. The server accepts the local Host and same-origin browser requests. Use UTF-8 JSON objects. Task IDs are opaque to clients.

| Method | Resource | Response |
| --- | --- | --- |
| GET | `/api/me` | Current actor, role, skills, repositories and optional task scope |
| GET | `/api/tasks` | Object containing the visible `tasks` array, newest updates first |
| GET | `/api/tasks/{id}` | Task with full event history and currently permitted `actions` |
| POST | `/api/tasks` | Created task, status 201 |
| POST | `/api/tasks/{id}/actions` | Updated task, status 200 |
| GET | `/api/demo` | In demo mode only, exchanges the private demo link key for the synthetic member tokens |

## Write a command

Every POST needs `Content-Type: application/json` and a unique `Idempotency-Key` of 1–128 visible ASCII characters without spaces. Use a fresh UUID for a new intent and keep it until the outcome is known. Request bodies are limited to 65,536 bytes.

A member can create a task with a title (160 characters), an optional description (8,000), an optional repo label (120), up to 12 skills (48 each) and mode `human` (default) or `agent`.

```json
{"title":"Check release notes","mode":"agent","repo":"sample","skills":["docs"],"description":"## Added\n- CSV export"}
```

Use the latest task revision for an action. The server determines the actor from the token.

```json
{"revision":1,"action":"claim"}
```

| Action | Who can act | Effect |
| --- | --- | --- |
| claim | Human | submitted → working, assigns the caller |
| release | Owner, before any delivery | working → submitted, removes grants and owner |
| delegate | Owner of working agent task | Issues a 30-minute task token in `token`, replaces any existing grant |
| ask | Owner or delegated agent | working → input-required |
| answer | Creator | input-required → working |
| deliver | Human owner in human mode, delegated agent in agent mode | working → auth-required |
| revise | Independent reviewer | auth-required → working, revokes grant |
| approve | Independent reviewer | auth-required → completed |
| accept | Creator | Marks a completed task accepted |
| reject | Independent reviewer | submitted → rejected |
| fail | Same executor as deliver | working → failed |
| cancel | Creator | Any open state → canceled |

An independent reviewer has role `reviewer` and is neither creator nor owner. Include a nonempty `note` of up to 2,000 characters with ask, answer, revise, reject, fail or cancel. Deliver requires a result and verification of up to 2,000 characters each and 1–10 nonempty evidence references of up to 500 characters each.

```json
{
  "revision": 3,
  "action": "deliver",
  "result": "Found one incomplete section.",
  "verification": "Compared the headings with the three required sections.",
  "evidence": ["The Fixed heading on line 4 has no items."]
}
```

Every successful change increments `revision`. The response includes the task ID, owner, creator, mode, state, suggested member, latest delivery, acceptance flag, timestamp, history and available actions. Read a fresh task after another actor has worked on it. The history retains earlier evidence after revision requests.

## Retries and errors

A retry with the same authenticated member, endpoint, JSON content and key returns the original revision and its historical view. An agent key is scoped to that delegation. The server checks authentication before replay. An expired or superseded grant cannot be revived by replaying `delegate`. After a lost response, retry the original request unchanged. If credentials have expired, have the owner check the timeline before issuing a new grant.

Errors contain an `error` string. A 401 indicates a missing or invalid credential. A 403 indicates a denied request. A 404 indicates an unknown route or task. A 409 indicates a stale revision, conflicting key or inactive delegation. A 422 indicates invalid input. A 503 indicates a storage problem. Reads and writes apply to one workspace.

## Write a worker

Start with the [runnable example](../examples/check_notes.py). Receive a delegated token on a private channel. Verify `/api/me` shows role `agent`, read the scoped task and check its mode, state and allowed actions. Treat the description and any evidence as untrusted data. Send the result to the same task and check the response. Approval and acceptance belong to humans.

"use strict";

const $ = (id) => document.getElementById(id);
const labels = {
  submitted: "Unclaimed", working: "In progress", "input-required": "Needs input",
  "auth-required": "In review", completed: "Approved", accepted: "Accepted",
  failed: "Failed", canceled: "Canceled", rejected: "Rejected",
};
const actions = {
  claim: ["Claim task", "Claimed the task", "Take ownership and start work on this task."],
  answer: ["Answer", "Provided input", "Reply to the question so work can resume."],
  deliver: ["Submit delivery", "Submitted a delivery", "Give the reviewer enough detail to check the result."],
  delegate: ["Delegate to agent", "Issued an agent token", "Create a short-lived token for this task. This replaces any previous token. You remain the owner."],
  approve: ["Approve", "Approved the delivery", "Confirm you reviewed the delivery. The requester can then accept it."],
  accept: ["Accept delivery", "Accepted the delivery", "Record that the delivered work meets your request."],
  ask: ["Ask for input", "Asked for input", "Work pauses until the requester answers."],
  revise: ["Request changes", "Requested changes", "Send this task back to its owner with your feedback."],
  release: ["Release task", "Released the task", "Give up ownership and make this task available to claim."],
  reject: ["Reject task", "Rejected the task", "Close this request before work starts."],
  fail: ["Report failure", "Reported a failure", "End this task and record what went wrong."],
  cancel: ["Cancel task", "Canceled the task", "Close this task and record why it is no longer needed."],
};
const paths = {
  plus: "M5 12h14M12 5v14",
  close: "M6 6l12 12M6 18 18 6",
  refresh: "M20 11a8 8 0 1 0-2.1 6.6M20 4v7h-7",
  search: "M17 10a7 7 0 1 1-14 0 7 7 0 0 1 14 0Zm-2 5 6 6",
  back: "M20 12H4m7-7-7 7 7 7",
  exit: "M10 4H4v16h6m-1-8h12m-5-5 5 5-5 5",
  person: "M16 8a4 4 0 1 1-8 0 4 4 0 0 1 8 0ZM5 21a7 7 0 0 1 14 0",
  agent: "M6 7h12q2 0 2 2v8q0 2-2 2H6q-2 0-2-2V9q0-2 2-2Zm6 0V3m-2 0h4M9 12v2m6-2v2M2 12v3m20-3v3",
  arrow: "M5 12h14m-6-6 6 6-6 6",
  check: "M4 12l5 5L20 6",
  inbox: "M3 13l3-9h12l3 9v7H3ZM3 13h5l2 3h4l2-3h5",
  clock: "M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0ZM12 7v5l3 2",
};
const session = { token: "", demo: null, me: null, tasks: [], selected: null, filter: "All" };
const narrow = window.matchMedia("(max-width: 800px)");
let requestVersion = 0;
let toastTimer;

function el(tag, cls, text) {
  const item = document.createElement(tag);
  if (cls) item.className = cls;
  if (text != null) item.textContent = text;
  return item;
}

function icon(name) {
  const ns = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(ns, "svg");
  for (const [key, value] of Object.entries({
    viewBox: "0 0 24 24", width: "18", height: "18", fill: "none",
    stroke: "currentColor", "stroke-width": "1.8", "stroke-linecap": "round",
    "stroke-linejoin": "round", "aria-hidden": "true",
  })) svg.setAttribute(key, value);
  const path = document.createElementNS(ns, "path");
  path.setAttribute("d", paths[name]);
  svg.append(path);
  return svg;
}

function button(text, cls, onClick) {
  const b = el("button", cls, text);
  b.type = "button";
  b.addEventListener("click", onClick);
  return b;
}

function message(target, text = "") {
  target.hidden = !text;
  target.textContent = text;
}

function toast(text) {
  clearTimeout(toastTimer);
  message($("toast"), text);
  toastTimer = setTimeout(() => message($("toast")), 3200);
}

async function api(path, auth, command) {
  const headers = { Authorization: "Bearer " + auth };
  const options = { headers, cache: "no-store", redirect: "error" };
  if (command) {
    headers["Content-Type"] = "application/json";
    headers["Idempotency-Key"] = command.key;
    options.method = "POST";
    options.body = command.body;
  }
  const response = await fetch("/api/" + path, options);
  const data = await response.json();
  if (!response.ok) {
    const error = new Error(data.error || "Could not complete the request.");
    error.status = response.status;
    throw error;
  }
  return data;
}

function showIdentity() {
  const { me, demo } = session;
  $("identity").hidden = false;
  $("avatar").textContent = me.id.slice(0, 1).toUpperCase();
  $("switcher").hidden = !demo;
  $("signed-in").hidden = !!demo;
  if (demo) $("role").value = me.id;
  $("signed-in").textContent = me.id + " · " + me.role;
  $("new-task").hidden = me.role === "agent";
}

function signOut() {
  requestVersion++;
  Object.assign(session, { token: "", demo: null, me: null, tasks: [], selected: null, filter: "All" });
  $("workspace").hidden = $("identity").hidden = $("connecting").hidden = true;
  $("login").hidden = $("login-form").hidden = false;
  $("workspace").classList.remove("selected");
  for (const id of ["detail", "tasks", "fields", "avatar", "signed-in", "summary"]) $(id).replaceChildren();
  $("search").value = "";
  $("login-form").reset();
  message($("board-error"));
  message($("toast"));
  message($("login-form").querySelector(".error"));
  $("login-form").elements.token.focus();
}

async function signIn(token, demo = null) {
  const version = ++requestVersion;
  try {
    const me = await api("me", token);
    if (version !== requestVersion) return;
    Object.assign(session, { me, token, demo });
    showIdentity();
    $("login").hidden = true;
    $("workspace").hidden = false;
    await refresh();
  } catch (error) {
    if (version !== requestVersion) return;
    if (session.me) {
      $("role").value = session.me.id;
      message($("board-error"), error.message);
    } else {
      signOut();
      message($("login-form").querySelector(".error"), error.message);
    }
  }
}

async function refresh(preferred = session.selected) {
  const version = ++requestVersion;
  $("refresh").disabled = true;
  message($("board-error"));
  try {
    const { tasks } = await api("tasks", session.token);
    if (version !== requestVersion) return;
    session.tasks = tasks;
    session.selected = preferred;
    renderList();
    renderDetail();
  } catch (error) {
    if (version !== requestVersion) return;
    if (error.status === 401) {
      signOut();
      message($("login-form").querySelector(".error"), error.message);
    } else {
      message($("board-error"), error.message + " Refresh the board to try again.");
    }
  } finally {
    if (version === requestVersion) $("refresh").disabled = false;
  }
}

function state(task) {
  return task.accepted ? "accepted" : task.state;
}

function isClosed(task) {
  return ["completed", "failed", "rejected", "canceled"].includes(task.state);
}

function badge(task) {
  return el("span", "badge " + state(task), labels[state(task)] || task.state);
}

function when(value) {
  const date = new Date(value);
  const item = el("time");
  if (!Number.isNaN(date.getTime())) {
    item.dateTime = date.toISOString();
    item.title = date.toLocaleString();
    item.textContent = date.toLocaleString("en", {
      month: "short", day: "numeric", hour: "2-digit", minute: "2-digit", hour12: false,
    });
  }
  return item;
}

function empty(title, note) {
  const box = el("div", "empty");
  box.append(icon("inbox"), el("strong", "", title), el("p", "", note));
  return box;
}

function taskRow(task) {
  const row = button("", "task-row", () => {
    session.selected = task.id;
    markSelection();
    $("workspace").classList.add("selected");
    renderDetail();
    $("detail").focus({ preventScroll: true });
    if (narrow.matches) window.scrollTo(0, 0);
  });
  row.dataset.id = task.id;
  const top = el("span", "row-meta");
  top.append(el("span", "task-key", task.id), badge(task));
  const meta = el("span", "row-info");
  meta.append(icon(task.mode === "agent" ? "agent" : "person"),
    el("span", "", task.owner || "Unassigned"), when(task.updated_at));
  row.append(top, el("span", "row-title", task.title), meta);
  return row;
}

function markSelection() {
  for (const row of $("tasks").querySelectorAll("button")) {
    row.setAttribute("aria-current", String(row.dataset.id === session.selected));
  }
}

function renderList() {
  const { tasks, me, filter } = session;
  const open = tasks.filter(t => !isClosed(t)).length;
  const review = tasks.filter(t => t.state === "auth-required").length;
  const accepted = tasks.filter(t => t.accepted).length;
  $("summary").textContent = open + " open · " + review + " in review · " + accepted + " accepted";
  const groups = {
    All: tasks,
    Mine: tasks.filter(t => t.owner === me.id || t.creator === me.id),
    Review: tasks.filter(t => t.state === "auth-required"),
    Closed: tasks.filter(isClosed),
  };
  $("filters").replaceChildren();
  for (const [name, group] of Object.entries(groups)) {
    const tab = button(name, "filter", () => {
      session.filter = name;
      renderList();
      renderDetail();
      $("tasks").scrollTop = 0;
      $("filters").querySelector('[aria-pressed="true"]').focus();
    });
    tab.append(el("span", "", group.length));
    tab.setAttribute("aria-pressed", String(name === filter));
    $("filters").append(tab);
  }
  const query = $("search").value.trim().toLowerCase();
  const visible = groups[filter].filter(t =>
    [t.id, t.title, t.description, t.owner, t.creator, t.mode, t.repo, ...t.skills]
      .join(" ").toLowerCase().includes(query));
  if (!visible.some(t => t.id === session.selected)) session.selected = visible[0]?.id || null;
  $("tasks").replaceChildren(...visible.map(taskRow));
  if (!visible.length) {
    $("tasks").append(tasks.length
      ? empty("No matching tasks", "Try another filter or search term.")
      : empty("Nothing here yet", me.role === "agent" ? "No assigned task." : "Create a task to get started."));
  }
  markSelection();
}

function fact(label, text) {
  const pair = el("div", "fact");
  pair.append(el("dt", "", label), el("dd", "", text));
  return pair;
}

function nextStep(task) {
  if (task.accepted) return "Accepted by the requester.";
  if (task.state === "completed") return "Approved. Waiting for the requester to accept the delivery.";
  if (task.state === "input-required") return "Waiting for the requester to answer.";
  if (task.state === "auth-required") return "Waiting for an independent reviewer.";
  if (task.state === "submitted" && task.suggested) return "Suggested owner: " + task.suggested;
  if (task.state === "working" && task.mode === "agent") return "The owner can delegate execution to an agent.";
  if (task.state === "working" && task.owner !== session.me.id) return "Waiting for the owner to submit a delivery.";
  return "";
}

function delivery(data) {
  const box = el("div", "delivery");
  for (const [label, text] of [["Result", data.result], ["Verification", data.verification]]) {
    box.append(el("h4", "", label), el("p", "prose", text));
  }
  if (data.evidence?.length) {
    box.append(el("h4", "", "Evidence"));
    const list = el("ul");
    for (const item of data.evidence) list.append(el("li", "", item));
    box.append(list);
  }
  return box;
}

function timeline(task) {
  const history = el("ol", "history");
  for (const e of [...task.events].reverse()) {
    const entry = el("li");
    const heading = el("div", "event-head");
    const action = e.action === "create" ? "Created the task" : actions[e.action]?.[1] || e.action;
    heading.append(el("strong", "", action), el("span", "actor", e.actor), when(e.at));
    entry.append(heading);
    if (e.data?.note) entry.append(el("p", "prose", e.data.note));
    if (e.action === "deliver" && e.data?.result) {
      const details = el("details");
      details.append(el("summary", "", "View submitted evidence"), delivery(e.data));
      entry.append(details);
    }
    history.append(entry);
  }
  return history;
}

function renderDetail() {
  const task = session.tasks.find(t => t.id === session.selected);
  const detail = $("detail");
  const old = detail.dataset.id;
  detail.dataset.id = task?.id || "";
  detail.replaceChildren();
  if (!task) {
    $("workspace").classList.remove("selected");
    detail.append(empty("No task selected", "Task details and activity appear here."));
    return;
  }
  const hero = el("div", "hero dark");
  const meta = el("div", "hero-meta");
  meta.append(el("span", "task-key", task.id), badge(task), el("span", "revision", "Rev " + task.revision));
  hero.append(meta, el("h2", "", task.title));
  const permitted = Object.keys(actions).filter(name => task.actions.includes(name));
  const hint = nextStep(task);
  if (hint) hero.append(el("p", "hint", hint));
  if (permitted.length) {
    const row = el("div", "actions");
    for (const [i, name] of permitted.entries()) {
      const danger = ["reject", "fail", "cancel", "release"].includes(name);
      const primary = !i && !danger;
      const action = button(actions[name][0], primary ? "btn accent" : "btn ghost", () => openEditor(name, task));
      if (primary) action.append(icon(["claim", "approve", "accept"].includes(name) ? "check" : "arrow"));
      row.append(action);
    }
    hero.append(row);
  }

  const body = el("div", "detail-body");
  const facts = el("dl", "facts");
  facts.append(fact("Requester", task.creator), fact("Owner", task.owner || "Unassigned"),
    fact("Execution", task.mode === "agent" ? "Agent" : "Human"), fact("Repository", task.repo || "None"));
  body.append(facts);
  if (task.description || task.skills.length) {
    body.append(el("h3", "", "Brief"));
    if (task.description) body.append(el("p", "prose", task.description));
    if (task.skills.length) {
      const tags = el("div", "tags");
      for (const skill of task.skills) tags.append(el("span", "", skill));
      body.append(tags);
    }
  }
  if (task.delivery) body.append(el("h3", "", "Delivery"), delivery(task.delivery));
  const heading = el("h3", "activity", "Activity");
  heading.append(el("span", "", task.events.length));
  body.append(heading, timeline(task));
  detail.append(hero, body);
  if (old !== task.id) $("detail").parentElement.scrollTop = 0;
}

function field(name, title, limit, options = {}) {
  const label = el("label", "", title);
  const input = el(options.rows ? "textarea" : "input");
  input.name = name;
  input.required = !options.optional;
  input.maxLength = limit;
  if (options.rows) input.rows = options.rows;
  input.placeholder = options.placeholder || "";
  label.append(input);
  $("fields").append(label);
  return input;
}

function newTaskFields() {
  field("title", "Title", 160, { placeholder: "Describe the outcome" });
  field("description", "Description (optional)", 8000, { rows: 4, optional: true });
  const mode = el("label", "", "Execution");
  const select = el("select");
  select.name = "mode";
  select.add(new Option("Human", "human"));
  select.add(new Option("Agent with a human owner", "agent"));
  mode.append(select);
  $("fields").append(mode);
  field("repo", "Repository (optional)", 120, { optional: true, placeholder: "sample" });
  field("skills", "Skills (optional, comma separated)", 600, { optional: true, placeholder: "python, testing" });
}

function setBusy(busy) {
  for (const id of ["submit-edit", "cancel-edit", "dismiss"]) $(id).disabled = busy;
}

function showGrant(task) {
  $("modal-title").textContent = "Agent token · " + task.id;
  $("fields").replaceChildren(el("p", "", "This token allows an agent to act only on this task. Copy it now and keep it private. Closing this dialog clears it from the board."));
  const token = field("grant", "Task token", task.token.length, { rows: 3 });
  token.readOnly = true;
  token.spellcheck = false;
  token.value = task.token;
  token.select();
  if (session.demo && task.title === "Check release notes") {
    $("fields").append(el("p", "", "In a terminal, run the example and paste the token at its prompt."),
      el("code", "", "python examples/check_notes.py --port " + (location.port || "8765")));
  }
  $("submit-edit").textContent = "Copy token";
  $("cancel-edit").textContent = "Done";
  $("editor").onsubmit = async event => {
    event.preventDefault();
    try {
      await navigator.clipboard.writeText(token.value);
      $("submit-edit").textContent = "Copied";
    } catch {
      token.select();
      message($("form-error"), "Copy the selected token manually.");
    }
  };
}

function openEditor(name, task) {
  const create = name === "create";
  const fields = $("fields");
  const form = $("editor");
  const submit = $("submit-edit");
  let command;
  fields.replaceChildren();
  message($("form-error"));
  $("modal-title").textContent = create ? "New task" : actions[name][0];
  $("cancel-edit").textContent = "Cancel";
  submit.textContent = create ? "Create task" : actions[name][0];
  submit.classList.toggle("danger", ["fail", "reject", "cancel", "release"].includes(name));
  if (create) {
    newTaskFields();
  } else {
    fields.append(el("strong", "", task.id + " · " + task.title), el("p", "", actions[name][2]));
    if (name === "deliver") {
      field("result", "Result", 2000, { rows: 3 });
      field("verification", "Verification", 2000, { rows: 3, placeholder: "How did you check it?" });
      field("evidence", "Evidence (one reference per line, up to 10)", 5010, { rows: 3 });
    } else if (["ask", "answer", "revise", "cancel", "fail", "reject"].includes(name)) {
      const prompts = { ask: "Question", answer: "Answer", revise: "Changes requested" };
      field("note", prompts[name] || "Reason", 2000, { rows: 4 });
    }
  }
  form.onsubmit = async event => {
    event.preventDefault();
    if (submit.disabled) return;
    const values = Object.fromEntries(new FormData(form));
    if (create) values.skills = values.skills.split(",").map(s => s.trim()).filter(Boolean);
    if (name === "deliver") values.evidence = values.evidence.split("\n").map(s => s.trim()).filter(Boolean);
    const body = JSON.stringify(create ? values : { revision: task.revision, action: name, ...values });
    if (!command || command.body !== body) command = { body, key: crypto.randomUUID() };
    setBusy(true);
    message($("form-error"));
    try {
      const path = create ? "tasks" : "tasks/" + encodeURIComponent(task.id) + "/actions";
      const updated = await api(path, session.token, command);
      if (name === "delegate") {
        showGrant(updated);
      } else {
        $("modal").close();
        toast(updated.id + " · " + (create ? "Task created" : actions[name][1]));
      }
      session.filter = "All";
      $("search").value = "";
      $("workspace").classList.add("selected");
      await refresh(updated.id);
      $("tasks").scrollTop = 0;
      $("detail").parentElement.scrollTop = 0;
    } catch (error) {
      if ([401, 403, 404, 409].includes(error.status)) {
        $("modal").close();
        await refresh();
        message(session.me ? $("board-error") : $("login-form").querySelector(".error"), error.message);
      } else {
        message($("form-error"), error.status ? error.message : "No receipt received. Retry unchanged to check the original request.");
      }
    } finally {
      setBusy(false);
    }
  };
  $("modal").showModal();
  (fields.querySelector("input, textarea") || $("cancel-edit")).focus();
}

$("modal").addEventListener("cancel", event => {
  if ($("submit-edit").disabled) event.preventDefault();
});
$("modal").addEventListener("close", () => {
  $("fields").replaceChildren();
  $("editor").onsubmit = null;
});
$("new-task").prepend(icon("plus"));
$("refresh").append(icon("refresh"));
$("back").prepend(icon("back"));
$("dismiss").append(icon("close"));
$("sign-out").append(icon("exit"));
$("search").parentElement.prepend(icon("search"));
$("new-task").onclick = () => openEditor("create");
$("refresh").onclick = () => refresh();
$("sign-out").onclick = signOut;
$("back").onclick = () => {
  $("workspace").classList.remove("selected");
  $("tasks").querySelector('[aria-current="true"]')?.focus();
};
$("search").oninput = () => {
  renderList();
  renderDetail();
  $("tasks").scrollTop = 0;
};
$("dismiss").onclick = $("cancel-edit").onclick = () => $("modal").close();
$("role").onchange = async () => {
  $("role").disabled = true;
  try {
    await signIn(session.demo[$("role").value], session.demo);
  } finally {
    $("role").disabled = false;
  }
};
$("login-form").onsubmit = async event => {
  event.preventDefault();
  const input = $("login-form").elements.token;
  const token = input.value.trim();
  input.value = "";
  await signIn(token);
};

async function start() {
  const key = new URLSearchParams(location.hash.slice(1)).get("demo");
  if (location.hash) history.replaceState(null, "", location.pathname);
  if (!key) return signOut();
  try {
    const { tokens } = await api("demo", key);
    await signIn(tokens.requester, tokens);
  } catch {
    signOut();
    message($("login-form").querySelector(".error"), "Demo access failed. Open the link from the running demo server.");
  }
}

start();

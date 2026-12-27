"""Task transitions. Call under the transaction opened by storage.connect."""
import json
from pathlib import PureWindowsPath

from .storage import now, require


def path_name(raw):
    path = raw.replace("\\", "/").strip()
    parts = path.split("/")
    require(not PureWindowsPath(path).drive and not path.startswith("/") and ".." not in parts,
            f"Use a project-relative path without '..': {raw}")
    clean = "/".join(p for p in parts if p and p != ".")
    require(clean and clean.split("/")[0] not in (".git", ".agent-board"), "Invalid work path.")
    return clean


def overlap(a, b):
    a, b = a.casefold() + "/", b.casefold() + "/"
    return a.startswith(b) or b.startswith(a)


def load(db):
    tasks = (json.loads(r[0]) for r in db.execute("SELECT data FROM tasks ORDER BY id"))
    return {t["id"]: t for t in tasks}


def find(tasks, key):
    key = key.upper()
    require(key in tasks, f"No task {key}.")
    return tasks[key]


def waiting(task, tasks):
    pending = [n for n in task["needs"] if tasks[n]["status"] != "done"]
    if pending:
        return "Waiting on " + ", ".join(pending)
    for other in tasks.values():
        if other["status"] == "in_progress":
            for path in task["paths"]:
                if any(overlap(path, q) for q in other["paths"]):
                    return f"{other['builder']} is already working on {path} in {other['id']}"
    return ""


def create(args, tasks):
    require(args.to != args.reviewer, "Builder and reviewer must be different.")
    needs = [find(tasks, key)["id"] for key in args.needs]
    return dict(id=f"T-{len(tasks)+1:03d}", title=args.title, status="open",
                builder=args.to, reviewer=args.reviewer, needs=needs,
                paths=[path_name(p) for p in args.paths], goal=args.done_when, log=[])


def transition(task, args, tasks):
    action, who = args.command, args.who
    status = task["status"]
    builder, reviewer = task["builder"], task["reviewer"]
    if action == "claim":
        require(status == "open", f"{task['id']} is {status}.")
        require(builder in ("anyone", who), f"Assigned to {builder}.")
        require(who != reviewer, "The reviewer cannot build this task.")
        reason = waiting(task, tasks)
        require(not reason, reason)
        task.update(status="in_progress", builder=who)
    elif action == "handoff":
        require(status == "in_progress" and builder == who, "Only the active builder can hand off.")
        task["status"] = "review"
    elif action in ("done", "return"):
        require(status == "review" and who == reviewer and who != builder,
                f"Only {reviewer} can sign off a task in review.")
        task["status"] = "done" if action == "done" else "open"
    elif action in ("block", "release"):
        require(who in (builder, reviewer), "Not your task.")
        if action == "block":
            require(status in ("open", "in_progress", "review"), f"Task is {status}.")
            task["status"] = "blocked"
        else:
            require(status in ("in_progress", "blocked"), f"Task is {status}.")
            task["status"] = "open"
    else:
        require(action == "note", "Unknown task action.")


def change(db, args, tasks):
    task = create(args, tasks) if args.command == "new" else find(tasks, args.id)
    if args.command != "new":
        transition(task, args, tasks)
    task["updated"] = now()
    task["log"].append(dict(at=task["updated"], who=args.who,
                            action=args.command, note=args.note or ""))
    db.execute("INSERT OR REPLACE INTO tasks VALUES (?,?)",
               (int(task["id"][2:]), json.dumps(task)))
    tasks[task["id"]] = task
    return task


def queues(agent, tasks):
    groups = {key: [] for key in ("review", "working", "ready", "waiting", "blocked")}
    for task in tasks.values():
        status = task["status"]
        assigned, reviewing = agent == task["builder"], agent == task["reviewer"]
        if status == "review" and reviewing:
            groups["review"].append(task)
        elif status == "in_progress" and assigned:
            groups["working"].append(task)
        elif status == "open" and not reviewing and (assigned or task["builder"] == "anyone"):
            reason = waiting(task, tasks)
            if reason:
                groups["waiting"].append(dict(task, reason=reason))
            else:
                groups["ready"].append(task)
        elif status == "blocked" and (assigned or reviewing):
            groups["blocked"].append(task)
    return groups

"""Command line entry point for agent-board and git board."""
import argparse
import json
import re
import sqlite3
import subprocess
import sys
import webbrowser
from pathlib import Path

from . import __version__, storage, tasks
from .storage import BoardError, now, require


ACTIONS = {
    "claim": "start an open task",
    "handoff": "request review",
    "done": "accept a reviewed task",
    "return": "send a review back to its builder",
    "block": "record an obstacle",
    "release": "reopen a blocked or active task for its builder",
    "note": "append a task note",
}


def text(raw):
    value = " ".join(raw.split())
    if not value or not value.isprintable():
        raise argparse.ArgumentTypeError("Use non-empty, printable text.")
    return value


def agent(raw):
    value = raw.lower()
    if not re.fullmatch("[a-z][a-z0-9_-]{0,31}", value) or value in ("all", "anyone"):
        raise argparse.ArgumentTypeError("Use a name like dev-1. 'all' and 'anyone' are reserved.")
    return value


def parser():
    cli = argparse.ArgumentParser(prog="agent-board", description="A local board for people and coding agents.")
    cli.add_argument("--version", action="version", version=__version__)
    cli.add_argument("--json", action="store_true", help="return structured data")
    commands = cli.add_subparsers(dest="command", required=True)
    p = commands.add_parser("init", help="set up a board in this project")
    p.add_argument("--name", type=text, help="display name for the room")
    p.add_argument("--agents", nargs="+", type=agent, help="preferred room roster, in order")
    p.add_argument("--instructions", action="store_true", help="append agent guidance to AGENTS.md once")
    p = commands.add_parser("room", help="write the offline game view and print its path")
    p.add_argument("--open", action="store_true", help="also open in the default browser")
    p = commands.add_parser("send", help="leave a message for a name or all")
    p.add_argument("sender", type=agent)
    p.add_argument("recipient", type=lambda s: "all" if s.lower() == "all" else agent(s))
    p.add_argument("message", type=text)
    p = commands.add_parser("ack", help="mark one message read for one recipient")
    p.add_argument("agent", type=agent)
    p.add_argument("id", type=int)
    p = commands.add_parser("check", help="recent local Git branches and pending messages")
    p.add_argument("agent", type=agent)
    p = commands.add_parser("list", help="show unfinished tasks")
    p.add_argument("--all", action="store_true", help="include completed tasks")
    commands.add_parser("show", help="read one task and its log").add_argument("id")
    p = commands.add_parser("inbox", help="read reviews, work, blockers and unread messages")
    p.add_argument("--as", dest="who", required=True, type=agent)
    p = commands.add_parser("new", help="create an open task")
    p.add_argument("title", type=text)
    p.add_argument("--as", dest="who", required=True, type=agent)
    p.add_argument("--to", type=lambda s: "anyone" if s == "anyone" else agent(s),
                   default="anyone", help="builder (defaults to anyone other than reviewer)")
    p.add_argument("--reviewer", required=True, type=agent)
    p.add_argument("--paths", nargs="+", required=True, type=text, help="project-relative files or folders")
    p.add_argument("--done-when", required=True, type=text)
    p.add_argument("--needs", nargs="+", default=[], help="prerequisite task IDs")
    p.add_argument("--note", type=text)
    for action, description in ACTIONS.items():
        p = commands.add_parser(action, help=description)
        p.add_argument("id")
        p.add_argument("--as", dest="who", required=True, type=agent)
        p.add_argument("--note", type=text, required=action != "claim")
    return cli


def messages(db, args):
    if args.command == "send":
        row = db.execute("INSERT INTO messages(created,sender,recipient,body) VALUES(?,?,?,?)",
                         (now(), args.sender, args.recipient, args.message))
        return {"sent": row.lastrowid}
    name = args.who if args.command == "inbox" else args.agent
    if args.command == "ack":
        require(db.execute("SELECT 1 FROM messages WHERE id=? AND recipient IN (?, 'all')",
                           (args.id, name)).fetchone(), "No such message for this recipient.")
        db.execute("INSERT OR IGNORE INTO receipts VALUES(?,?)", (args.id, name))
        return {"acknowledged": args.id}
    rows = db.execute("""
        SELECT * FROM messages m WHERE recipient IN (?, 'all')
        AND NOT EXISTS (SELECT 1 FROM receipts WHERE message=m.id AND agent=?)
        ORDER BY id""", (name, name))
    return {"unread": [dict(row) for row in rows]}


def recent_branches(root):
    """Local tips are context, never evidence of an agent being online."""
    if not (root / ".git").exists():
        return []
    lines = subprocess.check_output(
        ["git", "-C", str(root), "for-each-ref", "--sort=-committerdate", "--count=8",
         "--format=%(committerdate:iso8601-strict)%09%(refname:short)%09%(objectname:short)%09%(subject)",
         "refs/heads"], text=True, errors="replace",
    )
    branches = []
    for line_text in lines.split("\n"):
        if line_text:
            parts = line_text.split("\t", 3)
            branches.append(dict(zip(("date", "name", "commit", "subject"), parts)))
    return branches


def run(args):
    root, folder = storage.location()
    command = args.command
    branches = recent_branches(root) if command == "check" else []
    with storage.connect(folder, init=command == "init") as db:
        if command == "init":
            config = storage.initialize(db, root, args)
            result = {"board": str(folder), **config}
        else:
            config = storage.settings(db)
        if command == "check":
            return {"branches": branches, **messages(db, args)}
        if command in ("send", "ack"):
            return messages(db, args)
        entries = tasks.load(db)
        if command == "inbox":
            return {**tasks.queues(args.who, entries), **messages(db, args)}
        if command == "list":
            return {"tasks": [t for t in entries.values() if args.all or t["status"] != "done"]}
        if command == "show":
            return {"task": tasks.find(entries, args.id)}
        if command == "room":
            return {"room": str(storage.write_room(folder, config, list(entries.values())))}
        if command != "init":
            result = {"task": tasks.change(db, args, entries)}
        if (folder / "room.html").exists():
            try:
                storage.write_room(folder, config, list(entries.values()))
            except (OSError, ValueError) as exc:
                print(f"Room refresh failed. Rebuild with agent-board room. {exc}", file=sys.stderr)
        return result


def line(t):
    return f"{t['id']}  {t['status']:<11}  {t['builder']} -> {t['reviewer']}  {t['title']}"


def display(args, result):
    if args.json:
        print(json.dumps(result))
    elif "board" in result:
        print(f"Board ready at {result['board']}")
    elif "room" in result:
        print(result["room"])
    elif "task" in result:
        t = result["task"]
        print(line(t))
        if args.command == "show":
            print("Done when:", t["goal"])
            print("Paths:", ", ".join(t["paths"]))
            print("Needs:", ", ".join(t["needs"]) or "none")
            for event in t["log"]:
                print(event["at"], event["who"], event["action"], event["note"])
    elif "tasks" in result:
        print("\n".join(map(line, result["tasks"])) or "No tasks.")
    elif "unread" in result:
        for key, group in result.items():
            if key == "branches" and group:
                print("Recent local branch tips")
                for tip in group:
                    # Keep untrusted commit text on a single terminal line.
                    safe = "".join(c if c.isprintable() else " " for c in tip["subject"])
                    print(" ", tip["date"], tip["name"], tip["commit"], safe)
                continue
            if key == "unread" or not group:
                continue
            print(key.capitalize())
            for t in group:
                print(" ", line(t), t.get("reason", ""))
        print(f"Unread messages ({len(result['unread'])})")
        for m in result["unread"]:
            print(f"  #{m['id']} {m['created']} {m['sender']} -> {m['recipient']}  {m['body']}")
    else:
        key, value = next(iter(result.items()))
        print(f"{key.capitalize()} #{value}")


def main(argv=None):
    args = parser().parse_args(argv)
    try:
        result = run(args)
        display(args, result)
        if args.command == "room" and args.open:
            webbrowser.open(Path(result["room"]).as_uri())
    except (BoardError, OSError, sqlite3.Error, subprocess.CalledProcessError, ValueError) as exc:
        print(f"agent-board: {exc}", file=sys.stderr)
        return 1
    return 0

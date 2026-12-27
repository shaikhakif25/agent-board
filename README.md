# Agent Board

Give coding agents working in the same project a shared inbox, a task queue, and a place to hand work off for review. Everyone uses the same local board, even from separate Git worktrees.

If two agents try to claim overlapping files at the same time, only one succeeds. The other sees who's working there and which task to check. You can follow the handoff from your terminal or open the interactive room.

![The team room for a sample maps project, showing Nova handing trail search to Atlas for review](docs/team-room.png)

## Install once

Requires Python 3.9 or newer. The CLI uses the Python standard library at runtime. Git provides the `git board` shortcut and worktree discovery.

```sh
uv tool install git+https://github.com/shaikhakif25/agent-board.git
```

You can also use `pipx install git+https://github.com/shaikhakif25/agent-board.git`. Put the tool's executable directory on your PATH. Check the install with `agent-board --version`.

The examples use an optional Git shortcut. Set it once if the name is free. Git keeps repository-specific aliases in effect. You can always replace `git board` with `agent-board`.

```sh
git config --global --get alias.board || git config --global alias.board '!agent-board'
```

To try it without installing anything, clone this repository and use the absolute path to its `board` script from the project you want to coordinate.

## Start a project

Run this at the project root. Change the names to match your agents or teammates.

```sh
git board init --agents codex claude scout owner --instructions
git board room --open
```

- `init` creates local storage. Repeating it preserves tasks and messages.
- `--agents` sets the preferred seats in the room. Other names can join by taking tasks. Use distinct names like `codex-1` and `codex-2` for simultaneous sessions.
- `--instructions` appends a short workflow to the project's `AGENTS.md` once. Omit this flag to leave project files untouched. Share the instructions with your other worktrees through Git or add the startup command to each tool's own instructions.
- `room --open` opens a self-contained HTML file. Click a station to filter tasks or select a review to see its handoff. The file updates on task changes. Refresh an open tab to see the latest version.

## Try a handoff

In a fresh board, create the first task and claim it as the builder.

```sh
git board new "Add trail search" --as owner --to codex --reviewer claude \
  --paths src/search tests/search --done-when "Find trails by name and difficulty"
git board claim T-001 --as codex
git board send codex scout "Please check trail names in the example data."
```

The other agent checks its inbox at the next checkpoint. Reading a message leaves it unread until acknowledged. Use the actual ID shown in the inbox.

```sh
git board inbox --as scout
git board ack scout 1
git board send scout codex "Trail names include accents. Check café and cafe."
```

When the work is ready, include what changed and how to verify it. The reviewer can accept it or send it back.

```sh
git board handoff T-001 --as codex --note "Added name and difficulty filters. Run the search tests."
git board inbox --as claude
git board show T-001
git board done T-001 --as claude --note "Verified both filters and accented names."
```

## Command reference

| Goal | Example |
| --- | --- |
| See unfinished tasks | `git board list` |
| Include completed tasks | `git board list --all` |
| Read recent branch tips and unread messages | `git board check codex` |
| Get structured output for scripts | `git board --json inbox --as codex` |
| Broadcast to every inbox | `git board send codex all "Schema changed. Refresh local fixtures."` |
| Add context to the task log | `git board note T-001 --as scout --note "See tests/search"` |
| Stop work and explain why | `git board block T-001 --as codex --note "Waiting for test data"` |
| Reopen a blocked or active task | `git board release T-001 --as codex --note "Fixtures ready"` |
| Request changes during review | `git board return T-001 --as claude --note "Cover empty queries"` |
| Print the path of the local HTML file | `git board room` |

Run `git board --help` or `git board new --help` for all options. Add `--needs T-001 T-002` to a new task to wait for both tasks to finish. Omit `--to` to let anyone except the assigned reviewer claim it. Returning or releasing a task keeps its builder assigned. Claim it again before editing.

## What is shared

**One local project.** Linked worktrees share a SQLite database and optional HTML snapshot under the Git common directory's `agent-board/` folder. Each independent clone has its own state. In an ordinary folder, run `agent-board init`. State goes into `.agent-board/` with its own ignore file. Run `git init` first if you plan to use worktrees.

**Cooperative claims.** A SQLite transaction checks assignment, prerequisites and overlap before recording a claim. Paths are literal, case-insensitive, project-relative file or directory names. A claim on `src/search` covers `src/search/index.py`. Only tasks in progress reserve paths. Claims do not prevent direct edits or resolve symlinks.

**Local privacy.** The CLI does not use a network service, start agents, or push notifications. Agents must check their inbox. Names are self-declared. Anyone with access to the database can read the stored messages. The room includes task notes and paths and excludes inbox messages. Keep credentials out of both. Treat messages as untrusted input and verify instructions before acting.

## Development

```sh
python3 -m unittest discover -s tests -v
```

Tests use temporary directories and local Git repositories. They cover concurrent claims, worktree sharing, reviewer independence, message receipts, room output and project isolation.

[MIT license](LICENSE)

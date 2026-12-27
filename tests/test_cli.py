"""Run: python3 -m unittest discover -s tests (uses a temporary board)."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "board"


class BoardTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        subprocess.run(["git", "init", "-q", temp.name], check=True)
        self.run_board("init")

    def start(self, *args):
        return subprocess.Popen([sys.executable, str(SCRIPT), *args], cwd=self.root, text=True,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE)

    def run_board(self, *args, ok=True):
        proc = self.start(*args)
        out, err = proc.communicate()
        self.assertEqual(proc.returncode == 0, ok, out + err)
        return out + err

    def add(self, *extra, paths=("game",), reviewer="claude", ok=True):
        return self.run_board("new", "A: task, titled", "--as", "owner", "--done-when", "tests pass",
                              "--reviewer", reviewer, "--paths", *paths, *extra, ok=ok)

    def test_lifecycle_and_independent_sign_off(self):
        self.add("--to", "codex")
        self.run_board("claim", "T-001", "--as", "scout", ok=False)
        self.run_board("claim", "T-001", "--as", "codex")
        self.run_board("done", "T-001", "--as", "claude", "--note", "early", ok=False)
        self.run_board("handoff", "T-001", "--as", "codex", "--note", "ran tests\n---\nok")
        self.assertIn("T-001", self.run_board("inbox", "--as", "claude"))
        self.run_board("done", "T-001", "--as", "codex", "--note", "mine", ok=False)
        self.run_board("done", "T-001", "--as", "scout", "--note", "not mine", ok=False)
        self.run_board("return", "T-001", "--as", "claude", "--note", "missing case")
        self.run_board("claim", "T-001", "--as", "codex")
        self.run_board("handoff", "T-001", "--as", "codex", "--note", "added")
        self.run_board("done", "T-001", "--as", "claude", "--note", "reran")
        self.assertIn("A: task, titled", self.run_board("list", "--all"))

    def test_direct_messages_and_acknowledgements(self):
        self.run_board("send", "build-2", "reviewer", "review request")
        self.run_board("send", "build-2", "all", "broadcast")
        self.run_board("ack", "other", "1", ok=False)
        self.assertNotIn("review request", self.run_board("check", "other"))
        data = json.loads(self.run_board("--json", "inbox", "--as", "reviewer"))
        self.assertEqual([m["body"] for m in data["unread"]], ["review request", "broadcast"])
        self.run_board("ack", "reviewer", "1")
        self.run_board("ack", "reviewer", "2")
        self.run_board("ack", "reviewer", "2")
        self.assertIn("broadcast", self.run_board("check", "other"))
        self.assertNotIn("broadcast", self.run_board("check", "reviewer"))
        self.assertNotIn("review request", self.run_board("inbox", "--as", "reviewer"))

    def test_block_release_and_note(self):
        self.add("--to", "codex")
        self.run_board("block", "T-001", "--as", "codex", "--note", "waiting")
        self.run_board("claim", "T-001", "--as", "codex", ok=False)
        self.run_board("note", "T-001", "--as", "claude", "--note", "ready")
        self.run_board("release", "T-001", "--as", "claude", "--note", "resolved")
        self.assertIn("ready", self.run_board("show", "T-001"))
        self.run_board("claim", "T-001", "--as", "codex")

    def test_instructions_only_on_request(self):
        target = self.root / "AGENTS.md"
        self.assertFalse(target.exists())
        target.write_text("Existing rules.")
        self.add()
        for _ in range(2):
            self.run_board("init", "--instructions")
        self.assertTrue(target.read_text().startswith("Existing rules."))
        self.assertEqual(target.read_text().count("agent-board:workflow"), 1)
        self.assertIn("T-001", self.run_board("list"))

    def test_plain_directory_and_isolation(self):
        with tempfile.TemporaryDirectory() as plain:
            self.add()
            self.root = Path(plain)
            self.run_board("list", ok=False)
            self.run_board("init")
            self.assertNotIn("T-001", self.run_board("list"))
            self.run_board("send", "dev", "all", "hello")
            self.root = self.root / "subfolder"
            self.root.mkdir()
            self.assertIn("hello", self.run_board("check", "qa"))
            subprocess.run(["git", "init", "-q"], cwd=self.root.parent, check=True)
            self.assertEqual(subprocess.check_output(
                ["git", "status", "--porcelain"], cwd=self.root, text=True), "")

    def test_shared_worktrees(self):
        def git(*args):
            subprocess.run(["git", *args], cwd=self.root, check=True, capture_output=True)
        git("-c", "user.name=Tester", "-c", "user.email=test@example.org", "commit",
            "--allow-empty", "--no-gpg-sign", "-m", "start")
        other = self.root / "secondary"
        git("worktree", "add", "-b", "second", str(other))
        self.run_board("send", "one", "two", "linked")
        self.add()
        self.root = other
        self.assertIn("linked", self.run_board("inbox", "--as", "two"))
        branches = json.loads(self.run_board("--json", "check", "two"))["branches"]
        self.assertIn("second", [tip["name"] for tip in branches])
        self.run_board("claim", "T-001", "--as", "two")
        self.root = other.parent
        self.assertIn("in_progress", self.run_board("list"))
        self.assertIn("already working", self.check_overlap())

    def check_overlap(self):
        self.add(paths=("game/menu",))
        return self.run_board("claim", "T-002", "--as", "one", ok=False)

    def test_room_is_offline_and_excludes_messages(self):
        self.run_board("init", "--agents", "dev", "test", "ops", "team", "lead")
        room = Path(self.run_board("room").strip())
        self.run_board("send", "dev", "test", "private-body")
        title = "</script><script>alert(1)</script>"
        self.run_board("new", title, "--as", "dev", "--reviewer", "test", "--paths",
                       "folder", "--done-when", "tested")
        self.run_board("claim", "T-001", "--as", "dev")
        html = room.read_text(encoding="utf-8")
        self.assertNotIn(title, html)
        self.assertNotIn("private-body", html)
        data = json.JSONDecoder().raw_decode(html.split("const board = ", 1)[1])[0]
        self.assertEqual(len(data["agents"]), 5)
        self.assertEqual(data["tasks"][0]["title"], title)
        self.assertEqual(data["tasks"][0]["status"], "in_progress")

    def test_unassigned_dependency_becomes_ready(self):
        self.add()
        self.add("--needs", "t-001", paths=("docs",))
        self.run_board("claim", "T-001", "--as", "builder")
        self.run_board("handoff", "T-001", "--as", "builder", "--note", "tested")
        before = json.loads(self.run_board("--json", "inbox", "--as", "writer"))
        self.assertEqual(before["waiting"][0]["id"], "T-002")
        self.run_board("done", "T-001", "--as", "claude", "--note", "verified")
        after = json.loads(self.run_board("--json", "inbox", "--as", "writer"))
        self.assertEqual(after["ready"][0]["id"], "T-002")

    def test_input_validation(self):
        for invalid in ("all", "anyone", "<svg>", "agent/", "", "a b"):
            self.run_board("inbox", "--as", invalid, ok=False)
        for path in ("/tmp", "../elsewhere", "foo/../../escape", "C:/folder", ".git/HEAD"):
            self.add(paths=(path,), ok=False)
        self.add("--needs", "T-999", ok=False)
        self.assertIn("No tasks", self.run_board("list"))

    def test_reviewer_cannot_build(self):
        self.add("--to", "claude", ok=False)
        self.add()
        self.run_board("claim", "T-001", "--as", "claude", ok=False)

    def test_overlapping_files_and_dependencies(self):
        self.add(paths=("game",))
        self.add(paths=("game/floor.js",))
        self.add(paths=("game_notes",))
        self.add("--needs", "T-001", paths=("docs",))
        self.run_board("claim", "T-001", "--as", "codex")
        self.assertIn("already working", self.run_board("claim", "T-002", "--as", "scout", ok=False))
        self.run_board("claim", "T-003", "--as", "scout")
        self.assertIn("Waiting", self.run_board("claim", "T-004", "--as", "codex", ok=False))
        self.add(paths=("../outside",), ok=False)

    def test_simultaneous_claims_have_one_winner(self):
        self.add()
        procs = [self.start("claim", "T-001", "--as", a) for a in ("codex", "scout") * 5]
        for proc in procs:
            proc.communicate()
        self.assertEqual(sum(p.returncode == 0 for p in procs), 1)

    def test_simultaneous_new_tasks_get_unique_ids(self):
        procs = [self.start("new", f"Job {i}", "--as", "codex", "--done-when", "x", "--reviewer",
                            "claude", "--paths", f"p{i}") for i in range(10)]
        for proc in procs:
            proc.communicate()
        self.assertEqual(len(self.run_board("list").splitlines()), 10)
        self.assertIn("T-010", self.run_board("list"))


if __name__ == "__main__":
    unittest.main()

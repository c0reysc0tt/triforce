"""Tests for scripts/triforce, with a fake gh and real Git repositories."""

from __future__ import annotations

import importlib.machinery
import importlib.util
import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from test_check_spec_gate import ROOT, git, git_env

TRIFORCE = ROOT / "scripts" / "triforce"
FAKE_GH = Path(__file__).resolve().parent / "fake_gh.py"
OPTIONS = [{"id": f"OPT_{n}", "name": n} for n in ("Ready", "In Progress", "In Review", "Done")]
STATUS_FIELD = {"id": "FIELD_STATUS", "name": "Status", "type": "ProjectV2SingleSelectField", "options": OPTIONS}
AGENTS = """# Rules

## Project Commands
| Purpose | Command |
| --- | --- |
| Install / setup | _not set_ |
| Format check | `true` |
| Lint (fast) | `echo lint-ran \\| cat` |
| Unit tests (fast) | {unit} |
| Full test suite | `true` |
| Build / run | _not set_ |

## Next section
| Format check | `false` |
"""


UPGRADE = "triforce/upgrade"
GIT_IDENTITY = {"GIT_AUTHOR_NAME": "test", "GIT_AUTHOR_EMAIL": "test@example.com",
                "GIT_COMMITTER_NAME": "test", "GIT_COMMITTER_EMAIL": "test@example.com"}


def load_triforce():
    loader = importlib.machinery.SourceFileLoader("triforce_script", str(TRIFORCE))
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
    loader.exec_module(module)
    return module


def commit_all(path: Path, message: str) -> None:
    git(path, "add", "-A")
    git(path, "commit", "-q", "-m", message)


def item(number: int, status: str, repo: str = "owner/app") -> dict:
    return {"id": f"ITEM_{number}", "status": status,
            "content": {"type": "Issue", "number": number,
                        "url": f"https://github.com/{repo}/issues/{number}"}}


class TriforceTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.origin = self.tmp / "origin.git"
        git(self.tmp, "init", "-q", "--bare", str(self.origin))
        self.repo = self.tmp / "app"
        self.repo.mkdir()
        git(self.repo, "init", "-q")
        (self.repo / "AGENTS.md").write_text(AGENTS.format(unit="`true`"))
        (self.repo / "triforce.json").write_text(json.dumps({"board": {"owner": "owner", "number": 3}}))
        spec = self.repo / "specs" / "widget"
        spec.mkdir(parents=True)
        for name in ("requirements.md", "design.md", "tasks.md"):
            (spec / name).write_text(f"# {name}\n")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", "init")
        git(self.repo, "remote", "add", "origin", str(self.origin))
        git(self.repo, "push", "-q", "-u", "origin", "main")
        git(self.repo, "remote", "set-head", "origin", "main")
        self.state = {
            "repo": "owner/app",
            "fields": [STATUS_FIELD],
            "issues": {"7": {"state": "OPEN", "title": "Widget", "body": "Spec: specs/widget/\nImplements R1"}},
            "items": [item(7, "Ready")],
        }
        self.log = self.tmp / "gh.log"

    def run_tri(self, *args: str, stdin: str | None = None, cwd: Path | None = None,
                env: dict | None = None) -> subprocess.CompletedProcess:
        state_file = self.tmp / "state.json"
        state_file.write_text(json.dumps(self.state))
        full_env = git_env({**GIT_IDENTITY, "TRIFORCE_GH": str(FAKE_GH), "FAKE_GH_STATE": str(state_file),
                            "FAKE_GH_LOG": str(self.log), "TRIFORCE_CI_APPEAR_SECONDS": "0", **(env or {})})
        result = subprocess.run([sys.executable, str(TRIFORCE), *args], cwd=cwd or self.repo,
                                capture_output=True, text=True, input=stdin, env=full_env)
        self.state = json.loads(state_file.read_text())
        return result

    def calls(self) -> list[dict]:
        if not self.log.exists():
            return []
        return [json.loads(line) for line in self.log.read_text().splitlines()]

    def edits(self) -> list[list[str]]:
        return [c["args"] for c in self.calls() if c["args"][:2] == ["project", "item-edit"]]

    def assertOk(self, result: subprocess.CompletedProcess) -> None:
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)


class Status(TriforceTestCase):
    def test_sets_status_option(self) -> None:
        result = self.run_tri("status", "7", "in", "review")
        self.assertOk(result)
        self.assertIn("#7 -> In Review", result.stdout)
        [edit] = self.edits()
        self.assertEqual(edit[edit.index("--single-select-option-id") + 1], "OPT_In Review")
        self.assertEqual(edit[edit.index("--id") + 1], "ITEM_7")

    def test_unknown_status(self) -> None:
        result = self.run_tri("status", "7", "Blocked")
        self.assertEqual(result.returncode, 1)
        self.assertIn("unknown status", result.stderr)

    def test_board_without_option(self) -> None:
        self.state["fields"] = [{**STATUS_FIELD, "options": OPTIONS[:1]}]
        result = self.run_tri("status", "7", "Done")
        self.assertEqual(result.returncode, 1)
        self.assertIn("no 'Done' option", result.stderr)

    def test_no_board_configured(self) -> None:
        (self.repo / "triforce.json").write_text('{"board": null}')
        result = self.run_tri("status", "7", "Ready")
        self.assertEqual(result.returncode, 1)
        self.assertIn("setup-board", result.stderr)


class Next(TriforceTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.state["items"] = [item(5, "In Progress"), item(3, "Ready"), item(4, "Ready"),
                               item(1, "Ready", repo="owner/other"), item(6, "Ready")]
        self.state["issues"].update({
            "2": {"state": "OPEN", "body": ""},
            "3": {"state": "OPEN", "body": "Spec: specs/widget/\nBlocked by #2"},
            "4": {"state": "OPEN", "body": "Spec: specs/widget/"},
            "6": {"state": "OPEN", "body": "Spec: specs/widget/"},
        })

    def test_follows_board_order_not_issue_number(self) -> None:
        self.state["items"] = [item(6, "Ready"), item(4, "Ready")]
        self.assertEqual(self.run_tri("next").stdout.strip(), "6")

    def test_skips_blocked_and_picks_first_on_board(self) -> None:
        result = self.run_tri("next")
        self.assertOk(result)
        self.assertEqual(result.stdout.strip(), "4")
        self.assertIn("#3 is Ready but blocked by #2", result.stderr)

    def test_unblocked_once_blocker_closes(self) -> None:
        self.state["issues"]["2"]["state"] = "CLOSED"
        self.assertEqual(self.run_tri("next").stdout.strip(), "3")

    def test_skips_closed_issue(self) -> None:
        self.state["issues"]["2"]["state"] = "CLOSED"
        self.state["issues"]["3"]["state"] = "CLOSED"
        self.assertEqual(self.run_tri("next").stdout.strip(), "4")

    def test_none_ready(self) -> None:
        self.state["items"] = [item(5, "In Progress")]
        result = self.run_tri("next")
        self.assertEqual(result.returncode, 1)
        self.assertIn("No Ready issue", result.stderr)

    def test_skips_oldest_ready_gate_and_picks_next(self) -> None:
        self.state["items"] = [item(8, "Ready"), item(4, "Ready")]
        self.state["issues"]["8"] = {
            "state": "OPEN", "body": "Audit the release.",
            "labels": [{"name": "gate"}],
        }
        result = self.run_tri("next")
        self.assertOk(result)
        self.assertEqual(result.stdout.strip(), "4")

    def test_only_gate_issues_reports_how_many_skipped(self) -> None:
        self.state["items"] = [item(8, "Ready"), item(9, "Ready")]
        self.state["issues"]["8"] = {"state": "OPEN", "body": "", "labels": [{"name": "gate"}]}
        self.state["issues"]["9"] = {"state": "OPEN", "body": "", "labels": [{"name": "GATE"}]}
        result = self.run_tri("next")
        self.assertEqual(result.returncode, 1)
        self.assertIn("No Ready issue can start. Skipped 2 gate issues.", result.stderr)

    def test_one_skipped_gate_issue_is_singular(self) -> None:
        self.state["items"] = [item(8, "Ready")]
        self.state["issues"]["8"] = {"state": "OPEN", "body": "", "labels": [{"name": "gate"}]}
        result = self.run_tri("next")
        self.assertEqual(result.returncode, 1)
        self.assertIn("No Ready issue can start. Skipped 1 gate issue.", result.stderr)

    def test_gate_label_case_is_ignored(self) -> None:
        self.state["items"] = [item(8, "Ready"), item(4, "Ready")]
        self.state["issues"]["8"] = {"state": "OPEN", "body": "", "labels": [{"name": "Gate"}]}
        self.assertEqual(self.run_tri("next").stdout.strip(), "4")

    def test_blocked_by_open_gate_stays_blocked(self) -> None:
        self.state["items"] = [item(8, "Ready"), item(4, "Ready")]
        self.state["issues"]["8"] = {"state": "OPEN", "body": "", "labels": [{"name": "gate"}]}
        self.state["issues"]["4"]["body"] = "Spec: specs/widget/\nBlocked by #8"
        result = self.run_tri("next")
        self.assertEqual(result.returncode, 1)
        self.assertIn("#4 is Ready but blocked by #8", result.stderr)
        self.state["issues"]["8"]["state"] = "CLOSED"
        self.assertEqual(self.run_tri("next").stdout.strip(), "4")

    def test_unreadable_blocker_fails(self) -> None:
        self.state["items"] = [item(3, "Ready"), item(4, "Ready")]
        self.state["issues"]["3"]["body"] = "Spec: specs/widget/\nBlocked by #99"
        result = self.run_tri("next")
        self.assertEqual(result.returncode, 1)
        self.assertIn("could not read a blocking issue #99", result.stderr)
        self.assertNotEqual(result.stdout.strip(), "4")


class Start(TriforceTestCase):
    def worktree(self) -> Path:
        return self.tmp / "app.worktrees" / "feat" / "7-widget"

    def test_creates_worktree_and_claims(self) -> None:
        result = self.run_tri("start", "7")
        self.assertOk(result)
        path = self.worktree()
        self.assertIn(str(path), result.stdout)
        self.assertEqual(git(path, "branch", "--show-current"), "feat/7-widget")
        [edit] = self.edits()
        self.assertIn("OPT_In Progress", edit)

    def test_new_branch_does_not_track_main(self) -> None:
        self.assertOk(self.run_tri("start", "7"))
        tracking = subprocess.run(["git", "config", "--get", "branch.feat/7-widget.remote"],
                                  cwd=self.repo, capture_output=True, text=True)
        self.assertNotEqual(tracking.returncode, 0)

    def test_in_review_issue_stays_in_review(self) -> None:
        self.state["items"] = [item(7, "In Review")]
        result = self.run_tri("start", "7")
        self.assertOk(result)
        self.assertIn("stays In Review", result.stdout)
        self.assertEqual(self.edits(), [])

    def test_ready_issue_moves_to_in_progress(self) -> None:
        self.state["items"] = [item(7, "Ready")]
        self.assertOk(self.run_tri("start", "7"))
        [edit] = self.edits()
        self.assertIn("OPT_In Progress", edit)

    def test_reuses_worktree(self) -> None:
        self.assertOk(self.run_tri("start", "7"))
        self.assertOk(self.run_tri("start", "7", "--resume"))
        self.assertEqual(len(self.edits()), 1)

    def test_merges_pushed_commits(self) -> None:
        self.assertOk(self.run_tri("start", "7"))
        path = self.worktree()
        git(path, "push", "-q", "origin", "feat/7-widget")
        other = self.tmp / "owner-clone"
        git(self.tmp, "clone", "-q", "--branch", "feat/7-widget", str(self.origin), str(other))
        (other / "owner.txt").write_text("owner change\n")
        git(other, "add", "-A")
        git(other, "commit", "-q", "-m", "owner change")
        git(other, "push", "-q")
        self.assertOk(self.run_tri("start", "7", "--resume"))
        self.assertTrue((path / "owner.txt").exists())

    def test_existing_remote_branch_is_tracked(self) -> None:
        other = self.tmp / "owner-clone"
        git(self.tmp, "clone", "-q", str(self.origin), str(other))
        git(other, "switch", "-q", "-c", "feat/7-widget")
        (other / "owner.txt").write_text("x\n")
        git(other, "add", "-A")
        git(other, "commit", "-q", "-m", "owner start")
        git(other, "push", "-q", "-u", "origin", "feat/7-widget")
        self.assertOk(self.run_tri("start", "7"))
        self.assertTrue((self.worktree() / "owner.txt").exists())

    def test_issue_without_spec_path(self) -> None:
        self.state["issues"]["7"]["body"] = "no spec here"
        result = self.run_tri("start", "7")
        self.assertEqual(result.returncode, 1)
        self.assertIn("names no spec folder", result.stderr)

    def test_spec_not_on_default_branch(self) -> None:
        self.state["issues"]["7"]["body"] = "Spec: specs/gizmo/"
        result = self.run_tri("start", "7")
        self.assertEqual(result.returncode, 1)
        self.assertIn("specs/gizmo/ is incomplete", result.stderr)
        self.assertEqual(self.edits(), [])

    def test_closed_issue(self) -> None:
        self.state["issues"]["7"]["state"] = "CLOSED"
        self.assertIn("not open", self.run_tri("start", "7").stderr)

    def test_refuses_gate_issue_before_anything_else(self) -> None:
        self.state["issues"]["7"]["labels"] = [{"name": "GATE"}]
        self.state["issues"]["7"]["body"] = "no spec here"
        self.state["items"] = [item(7, "Ready")]
        fetch_head = self.repo / ".git" / "FETCH_HEAD"
        self.assertFalse(fetch_head.exists())
        result = self.run_tri("start", "7")
        self.assertEqual(result.returncode, 1)
        self.assertIn("gate issue for the Owner, Planner or Reviewer", result.stderr)
        self.assertFalse(self.worktree().exists())
        self.assertEqual(self.edits(), [])
        self.assertFalse(fetch_head.exists())
        self.assertFalse([c for c in self.calls() if c["args"][:2] == ["project", "item-add"]])

    def test_refuses_gate_after_work_started_and_leaves_state(self) -> None:
        self.state["items"] = [item(7, "Ready")]
        self.assertOk(self.run_tri("start", "7"))
        path = self.worktree()
        branch = git(path, "branch", "--show-current")
        edits_before = list(self.edits())
        self.state["issues"]["7"]["labels"] = [{"name": "Gate"}]
        self.state["items"] = [item(7, "In Progress")]
        result = self.run_tri("start", "7", "--resume")
        self.assertEqual(result.returncode, 1)
        self.assertIn("gate issue for the Owner, Planner or Reviewer", result.stderr)
        self.assertTrue(path.is_dir())
        self.assertEqual(git(path, "branch", "--show-current"), branch)
        self.assertEqual(self.edits(), edits_before)

    def test_works_from_inside_a_worktree(self) -> None:
        self.assertOk(self.run_tri("start", "7"))
        self.assertOk(self.run_tri("start", "7", "--resume", cwd=self.worktree()))

    def test_merges_spec_fix_from_default_branch(self) -> None:
        self.assertOk(self.run_tri("start", "7"))
        (self.worktree() / "work.txt").write_text("work\n")
        commit_all(self.worktree(), "work")
        (self.repo / "specs" / "widget" / "design.md").write_text("# design, fixed\n")
        commit_all(self.repo, "fix design")
        git(self.repo, "push", "-q")
        result = self.run_tri("start", "7", "--resume")
        self.assertOk(result)
        self.assertIn("Merged 1 new commit(s) from origin/main", result.stdout)
        self.assertEqual((self.worktree() / "specs" / "widget" / "design.md").read_text(), "# design, fixed\n")
        self.assertTrue((self.worktree() / "work.txt").exists())

    def test_up_to_date_branch_is_not_merged(self) -> None:
        self.assertOk(self.run_tri("start", "7"))
        self.assertNotIn("Merged", self.run_tri("start", "7", "--resume").stdout)

    def test_no_merge_over_uncommitted_changes(self) -> None:
        self.assertOk(self.run_tri("start", "7"))
        (self.worktree() / "AGENTS.md").write_text("work in progress\n")
        (self.repo / "specs" / "widget" / "design.md").write_text("# design, fixed\n")
        commit_all(self.repo, "fix design")
        git(self.repo, "push", "-q")
        result = self.run_tri("start", "7", "--resume")
        self.assertOk(result)
        self.assertIn("Not merging 1 new commit(s)", result.stderr)
        self.assertEqual((self.worktree() / "AGENTS.md").read_text(), "work in progress\n")
        self.assertEqual((self.worktree() / "specs" / "widget" / "design.md").read_text(), "# design.md\n")

    def test_merge_never_overwrites_ignored_files(self) -> None:
        self.assertOk(self.run_tri("start", "7"))
        (self.repo / ".git" / "info" / "exclude").write_text("notes.txt\n")
        (self.worktree() / "notes.txt").write_text("mine\n")
        (self.repo / "notes.txt").write_text("tracked on main\n")
        git(self.repo, "add", "-f", "notes.txt")
        git(self.repo, "commit", "-q", "-m", "track notes")
        git(self.repo, "push", "-q")
        result = self.run_tri("start", "7", "--resume")
        self.assertEqual(result.returncode, 1)
        self.assertIn("could not merge origin/main", result.stderr)
        self.assertEqual((self.worktree() / "notes.txt").read_text(), "mine\n")

    def test_merge_conflict_is_aborted(self) -> None:
        self.assertOk(self.run_tri("start", "7"))
        (self.worktree() / "AGENTS.md").write_text("branch\n")
        commit_all(self.worktree(), "branch edit")
        (self.repo / "AGENTS.md").write_text("main\n")
        commit_all(self.repo, "main edit")
        git(self.repo, "push", "-q")
        result = self.run_tri("start", "7", "--resume")
        self.assertEqual(result.returncode, 1)
        self.assertIn("could not merge origin/main", result.stderr)
        self.assertEqual((self.worktree() / "AGENTS.md").read_text(), "branch\n")
        self.assertEqual(git(self.worktree(), "status", "--porcelain"), "")


class StartEligibility(TriforceTestCase):
    def worktree(self, number: int = 7) -> Path:
        slug = "widget"
        return self.tmp / "app.worktrees" / "feat" / f"{number}-{slug}"

    def fetch_head(self) -> Path:
        return self.repo / ".git" / "FETCH_HEAD"

    def prepare_merged_worktree(self) -> Path:
        old = self.worktree(8)
        if not old.exists():
            self.state["issues"]["8"] = {"state": "OPEN", "title": "Gadget", "body": "Spec: specs/widget/"}
            items = [entry for entry in self.state["items"] if entry["content"]["number"] != 8]
            items.append(item(8, "Ready"))
            self.state["items"] = items
            self.assertOk(self.run_tri("start", "8"))
            git(old, "push", "-q", "origin", "feat/8-widget")
            self.state["merged_prs"] = [{"headRefName": "feat/8-widget",
                                         "headRefOid": git(old, "rev-parse", "HEAD")}]
        if self.fetch_head().exists():
            self.fetch_head().unlink()
        if self.log.exists():
            self.log.write_text("")
        return old

    def assert_refused_without_change(self, result: subprocess.CompletedProcess, merged: Path) -> None:
        self.assertEqual(result.returncode, 1, result.stderr + result.stdout)
        self.assertFalse(self.fetch_head().exists())
        self.assertFalse(self.worktree().exists())
        self.assertEqual(git(self.repo, "branch", "--list", "feat/7-widget"), "")
        self.assertTrue(merged.exists())
        self.assertEqual(self.edits(), [])
        self.assertFalse([c for c in self.calls() if c["args"][:2] == ["project", "item-add"]])

    def start(self, *extra: str) -> subprocess.CompletedProcess:
        return self.run_tri("start", "7", *extra)

    def test_ready_unblocked_claims_with_or_without_resume(self) -> None:
        for flag in ((), ("--resume",)):
            with self.subTest(flag=flag):
                self.state["items"] = [item(7, "Ready")]
                if self.worktree().exists():
                    git(self.repo, "worktree", "remove", str(self.worktree()))
                    git(self.repo, "branch", "-D", "feat/7-widget")
                result = self.start(*flag)
                self.assertOk(result)
                self.assertTrue(self.worktree().is_dir())
                self.assertIn("OPT_In Progress", self.edits()[-1])

    def test_ready_blocked_refuses_with_or_without_resume(self) -> None:
        self.state["issues"]["2"] = {"state": "OPEN", "body": ""}
        self.state["issues"]["7"]["body"] = "Spec: specs/widget/\nBlocked by #2"
        for flag in ((), ("--resume",)):
            with self.subTest(flag=flag):
                merged = self.prepare_merged_worktree()
                result = self.start(*flag)
                self.assert_refused_without_change(result, merged)
                self.assertIn("blocked by #2", result.stderr)

    def test_in_progress_refuses_without_resume_and_continues_with_it(self) -> None:
        self.state["items"] = [item(7, "In Progress")]
        merged = self.prepare_merged_worktree()
        refused = self.start()
        self.assert_refused_without_change(refused, merged)
        self.assertIn("already In Progress", refused.stderr)
        self.assertIn("--resume", refused.stderr)
        self.assertIn("Owner asks to resume", refused.stderr)
        resumed = self.start("--resume")
        self.assertOk(resumed)
        self.assertTrue(self.worktree().is_dir())
        self.assertEqual(self.edits(), [])
        self.assertFalse(merged.exists())

    def test_in_review_continues_with_or_without_resume(self) -> None:
        for flag in ((), ("--resume",)):
            with self.subTest(flag=flag):
                self.state["items"] = [item(7, "in review")]
                if self.worktree().exists():
                    git(self.repo, "worktree", "remove", str(self.worktree()))
                    git(self.repo, "branch", "-D", "feat/7-widget")
                result = self.start(*flag)
                self.assertOk(result)
                self.assertIn("stays In Review", result.stdout)
                self.assertEqual(self.edits(), [])

    def test_done_other_missing_and_off_board_refuse_with_or_without_resume(self) -> None:
        cases = [
            ([item(7, "Done")], "Done"),
            ([item(7, "Blocked")], "Blocked"),
            ([{"id": "ITEM_7", "content": item(7, "Ready")["content"]}], "no board status"),
            ([], "not on the board"),
            ([item(7, "Ready", repo="owner/other")], "not on the board"),
        ]
        for items, named in cases:
            for flag in ((), ("--resume",)):
                with self.subTest(items=items, flag=flag):
                    self.state["items"] = items
                    merged = self.prepare_merged_worktree()
                    # prepare_merged_worktree adds issue 8; restore the case under test for issue 7.
                    kept = [entry for entry in self.state["items"] if entry["content"]["number"] != 7]
                    self.state["items"] = kept + items
                    result = self.start(*flag)
                    self.assert_refused_without_change(result, merged)
                    self.assertIn(named, result.stderr)
                    self.assertIn("Ready first", result.stderr)

    def test_closed_and_missing_spec_path_refuse_before_any_change(self) -> None:
        merged = self.prepare_merged_worktree()
        self.state["issues"]["7"]["state"] = "CLOSED"
        closed = self.start()
        self.assert_refused_without_change(closed, merged)
        self.assertIn("not open", closed.stderr)
        self.state["issues"]["7"]["state"] = "OPEN"
        self.state["issues"]["7"]["body"] = "no spec here"
        missing = self.start()
        self.assert_refused_without_change(missing, merged)
        self.assertIn("names no spec folder", missing.stderr)

    def test_no_board_or_unreadable_board_refuses_before_any_change(self) -> None:
        merged = self.prepare_merged_worktree()
        (self.repo / "triforce.json").write_text('{"board": null}')
        missing = self.start()
        self.assert_refused_without_change(missing, merged)
        self.assertIn("setup-board", missing.stderr)
        (self.repo / "triforce.json").write_text(json.dumps({"board": {"owner": "owner", "number": 3}}))
        self.state["item_list_error"] = "board read failed"
        unreadable = self.start()
        self.assert_refused_without_change(unreadable, merged)
        self.assertIn("board read failed", unreadable.stderr)

    def test_unreadable_blocker_when_claiming_refuses_before_any_change(self) -> None:
        self.state["issues"]["7"]["body"] = "Spec: specs/widget/\nBlocked by #99"
        merged = self.prepare_merged_worktree()
        result = self.start()
        self.assert_refused_without_change(result, merged)
        self.assertIn("could not read a blocking issue #99", result.stderr)

    def test_start_and_next_share_open_blockers(self) -> None:
        self.state["issues"]["2"] = {"state": "OPEN", "body": ""}
        self.state["issues"]["3"] = {"state": "CLOSED", "body": ""}
        self.state["issues"]["7"]["body"] = "Spec: specs/widget/\nBlocked by #2 and #3"
        self.state["items"] = [item(7, "Ready")]
        nxt = self.run_tri("next")
        started = self.start()
        self.assertEqual(nxt.returncode, 1)
        self.assertIn("#7 is Ready but blocked by #2", nxt.stderr)
        self.assertNotIn("#3", nxt.stderr)
        self.assertEqual(started.returncode, 1)
        self.assertIn("blocked by #2", started.stderr)
        self.assertNotIn("#3", started.stderr)
        source = TRIFORCE.read_text(encoding="utf-8")
        self.assertIn("waiting, unreadable = read_blockers(issue.get(\"body\") or \"\")", source)
        self.assertIn("waiting, unreadable = read_blockers(body)", source)
        self.assertIn("def read_blockers(body: str)", source)

    def test_blockers_warn_on_resume_and_review_but_do_not_stop(self) -> None:
        self.state["issues"]["2"] = {"state": "OPEN", "body": ""}
        self.state["issues"]["7"]["body"] = "Spec: specs/widget/\nBlocked by #2"
        self.state["items"] = [item(7, "In Progress")]
        resumed = self.start("--resume")
        self.assertOk(resumed)
        self.assertIn("blocked by #2", resumed.stderr)
        self.assertEqual(self.edits(), [])
        git(self.repo, "worktree", "remove", str(self.worktree()))
        git(self.repo, "branch", "-D", "feat/7-widget")
        self.state["items"] = [item(7, "In Review")]
        reviewed = self.start()
        self.assertOk(reviewed)
        self.assertIn("blocked by #2", reviewed.stderr)
        self.assertIn("stays In Review", reviewed.stdout)

    def test_unreadable_blocker_warns_when_resuming_or_revising(self) -> None:
        self.state["issues"]["7"]["body"] = "Spec: specs/widget/\nBlocked by #99"
        self.state["items"] = [item(7, "In Progress")]
        resumed = self.start("--resume")
        self.assertOk(resumed)
        self.assertIn("could not read a blocking issue", resumed.stderr)
        git(self.repo, "worktree", "remove", str(self.worktree()))
        git(self.repo, "branch", "-D", "feat/7-widget")
        self.state["items"] = [item(7, "In Review")]
        reviewed = self.start()
        self.assertOk(reviewed)
        self.assertIn("could not read a blocking issue", reviewed.stderr)

    def test_open_and_unreadable_blockers_are_named_together(self) -> None:
        self.state["issues"]["2"] = {"state": "OPEN", "body": ""}
        orders = (
            "Spec: specs/widget/\nBlocked by #2 and #99",
            "Spec: specs/widget/\nBlocked by #99 and #2",
        )
        for body in orders:
            with self.subTest(body=body, path="claim"):
                if self.worktree().exists():
                    git(self.repo, "worktree", "remove", str(self.worktree()))
                    git(self.repo, "branch", "-D", "feat/7-widget")
                self.state["issues"]["7"]["body"] = body
                self.state["items"] = [item(7, "Ready")]
                merged = self.prepare_merged_worktree()
                result = self.start()
                self.assert_refused_without_change(result, merged)
                self.assertIn("blocked by #2", result.stderr)
                self.assertIn("could not read a blocking issue #99", result.stderr)
            for status, extra, path in (
                ("In Progress", ("--resume",), "resume"),
                ("In Review", (), "revise"),
            ):
                with self.subTest(body=body, path=path):
                    if self.worktree().exists():
                        git(self.repo, "worktree", "remove", str(self.worktree()))
                        git(self.repo, "branch", "-D", "feat/7-widget")
                    self.state["issues"]["7"]["body"] = body
                    self.state["items"] = [item(7, status)]
                    result = self.start(*extra)
                    self.assertOk(result)
                    self.assertIn("blocked by #2", result.stderr)
                    self.assertIn("could not read a blocking issue #99", result.stderr)
                    if status == "In Review":
                        self.assertIn("stays In Review", result.stdout)

    def test_status_change_before_claim_leaves_worktree_and_status(self) -> None:
        self.state["items"] = [item(7, "Ready")]
        self.state["flip_after_item_list"] = {"issue": 7, "status": "In Progress"}
        result = self.start()
        self.assertEqual(result.returncode, 1)
        self.assertIn("status changed", result.stderr)
        self.assertIn("In Progress", result.stderr)
        self.assertTrue(self.worktree().is_dir())
        self.assertEqual(self.edits(), [])
        self.assertEqual(self.state["items"][0]["status"], "In Progress")

    def test_claim_writes_the_card_from_the_last_board_read(self) -> None:
        result = self.start()
        self.assertOk(result)
        calls = [c["args"][:2] for c in self.calls()]
        self.assertEqual(calls[-2:], [["project", "item-list"], ["project", "item-edit"]])
        self.assertFalse([c for c in self.calls() if c["args"][:2] == ["project", "item-add"]])
        [edit] = self.edits()
        self.assertEqual(edit[edit.index("--id") + 1], "ITEM_7")

    def test_status_change_during_claim_preparation_leaves_worktree_and_status(self) -> None:
        self.state["mutate_on_project_view"] = {"issue": 7, "status": "In Review"}
        result = self.start()
        self.assertEqual(result.returncode, 1)
        self.assertIn("status changed", result.stderr)
        self.assertIn("In Review", result.stderr)
        self.assertTrue(self.worktree().is_dir())
        self.assertEqual(self.edits(), [])
        self.assertFalse([c for c in self.calls() if c["args"][:2] == ["project", "item-add"]])
        self.assertEqual(self.state["items"][0]["status"], "In Review")
        calls = [c["args"][:2] for c in self.calls()]
        self.assertEqual(calls[-1], ["project", "item-list"])

    def test_card_removal_during_claim_preparation_does_not_add_it_back(self) -> None:
        self.state["mutate_on_project_view"] = {"issue": 7, "remove": True}
        result = self.start()
        self.assertEqual(result.returncode, 1)
        self.assertIn("status changed", result.stderr)
        self.assertIn("not on the board", result.stderr)
        self.assertTrue(self.worktree().is_dir())
        self.assertEqual(self.edits(), [])
        self.assertFalse([c for c in self.calls() if c["args"][:2] == ["project", "item-add"]])
        self.assertFalse([entry for entry in self.state["items"]
                          if entry["content"]["number"] == 7])
        calls = [c["args"][:2] for c in self.calls()]
        self.assertEqual(calls[-1], ["project", "item-list"])

    def test_owner_in_progress_without_branch_needs_resume(self) -> None:
        self.state["items"] = [item(7, "In Progress")]
        refused = self.start()
        self.assertEqual(refused.returncode, 1)
        self.assertFalse(self.worktree().exists())
        resumed = self.start("--resume")
        self.assertOk(resumed)
        self.assertTrue(self.worktree().is_dir())
        self.assertEqual(self.edits(), [])

    def test_existing_worktree_does_not_allow_start_without_resume(self) -> None:
        self.assertOk(self.start())
        refused = self.start()
        self.assertEqual(refused.returncode, 1)
        self.assertIn("already In Progress", refused.stderr)
        self.assertTrue(self.worktree().is_dir())

    def test_missing_spec_on_default_branch_leaves_issue_ready(self) -> None:
        self.state["issues"]["7"]["body"] = "Spec: specs/gizmo/"
        first = self.start()
        self.assertEqual(first.returncode, 1)
        self.assertIn("specs/gizmo/ is incomplete", first.stderr)
        self.assertEqual(self.edits(), [])
        self.assertEqual(self.state["items"][0]["status"], "Ready")
        gizmo = self.tmp / "app.worktrees" / "feat" / "7-gizmo"
        self.assertTrue(gizmo.exists())
        second = self.start()
        self.assertEqual(second.returncode, 1)
        self.assertIn("specs/gizmo/ is incomplete", second.stderr)
        self.assertEqual(self.state["items"][0]["status"], "Ready")

    def test_reopened_done_issue_is_refused(self) -> None:
        self.state["items"] = [item(7, "Done")]
        result = self.start()
        self.assertEqual(result.returncode, 1)
        self.assertIn("Done", result.stderr)
        self.assertIn("Ready first", result.stderr)

    def test_resume_with_another_command_is_a_usage_error(self) -> None:
        result = self.run_tri("next", "--resume")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("unrecognized arguments: --resume", result.stderr)

    def test_start_rules_are_documented(self) -> None:
        usage = TRIFORCE.read_text(encoding="utf-8")
        agents = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
        docs = (ROOT / "docs" / "triforce.md").read_text(encoding="utf-8")
        worker = (ROOT / ".agents" / "roles" / "worker.md").read_text(encoding="utf-8")
        for text in (usage, agents, docs, worker):
            self.assertIn("--resume", text)
        self.assertIn("start <n> --resume", agents)
        self.assertIn("start <n> --resume", docs)
        self.assertIn("only if this session claimed the issue or the Owner asked to resume it", worker)
        self.assertIn("never add it just because `start` refused", worker)
        self.assertIn("report its message and stop", worker)
        for text in (usage, agents, docs, worker):
            self.assertIn("eligibility refusal", text)
            self.assertIn("checked before any work", text)
            self.assertIn("changes nothing", text)
            self.assertIn("late refusal because the status changed", text)
            self.assertIn("prepared worktree and the board as they are", text)
            self.assertIn("Open blockers stop only a claim", text)
            self.assertIn("resume and revision continue with a warning", text)


class Cleanup(TriforceTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.state["issues"]["8"] = {"state": "OPEN", "title": "Gadget", "body": "Spec: specs/widget/"}
        self.state["items"] = [item(7, "Ready"), item(8, "Ready")]
        self.assertOk(self.run_tri("start", "7"))
        self.old = self.tmp / "app.worktrees" / "feat" / "7-widget"
        git(self.old, "push", "-q", "origin", "feat/7-widget")
        self.state["merged_prs"] = [{"headRefName": "feat/7-widget", "headRefOid": git(self.old, "rev-parse", "HEAD")}]

    def test_removes_merged_worktree(self) -> None:
        result = self.run_tri("start", "8")
        self.assertOk(result)
        self.assertIn("Removed merged worktree", result.stdout)
        self.assertFalse(self.old.exists())
        self.assertEqual(git(self.repo, "branch", "--list", "feat/7-widget"), "")
        self.assertEqual(sorted(f.name for f in self.old.parent.iterdir()), ["8-widget"])

    def test_keeps_worktree_with_local_changes(self) -> None:
        (self.old / "notes.txt").write_text("unsaved\n")
        result = self.run_tri("start", "8")
        self.assertOk(result)
        self.assertIn("Kept", result.stderr)
        self.assertTrue((self.old / "notes.txt").exists())

    def test_keeps_worktree_with_commits_after_merge(self) -> None:
        (self.old / "more.txt").write_text("more\n")
        commit_all(self.old, "after merge")
        self.assertOk(self.run_tri("start", "8"))
        self.assertTrue(self.old.exists())

    def test_keeps_worktree_with_ignored_files(self) -> None:
        (self.repo / ".git" / "info" / "exclude").write_text(".env\n")
        (self.old / ".env").write_text("secret\n")
        result = self.run_tri("start", "8")
        self.assertOk(result)
        self.assertIn("holds ignored files (.env)", result.stderr)
        self.assertIn("triforce clean", result.stderr)
        self.assertTrue((self.old / ".env").exists())

    def test_clean_lists_then_removes_with_yes(self) -> None:
        (self.repo / ".git" / "info" / "exclude").write_text(".env\n")
        (self.old / ".env").write_text("secret\n")
        result = self.run_tri("clean")
        self.assertOk(result)
        self.assertIn("ignored files that go with it: .env", result.stdout)
        self.assertIn("Nothing removed", result.stdout)
        self.assertTrue(self.old.exists())
        result = self.run_tri("clean", "--yes")
        self.assertOk(result)
        self.assertIn("Removed merged worktree", result.stdout)
        self.assertFalse(self.old.exists())
        self.assertFalse(self.old.parent.exists())
        self.assertTrue((self.tmp / "app.worktrees").exists())

    def test_clean_keeps_local_commits(self) -> None:
        (self.old / "more.txt").write_text("more\n")
        commit_all(self.old, "after merge")
        result = self.run_tri("clean", "--yes")
        self.assertOk(result)
        self.assertIn("local changes or commits", result.stdout)
        self.assertTrue(self.old.exists())

    def test_keeps_unmerged_worktree(self) -> None:
        self.state["merged_prs"] = []
        self.assertOk(self.run_tri("start", "8"))
        self.assertTrue(self.old.exists())

    def test_keeps_worktree_it_runs_in(self) -> None:
        result = self.run_tri("start", "8", cwd=self.old)
        self.assertOk(result)
        self.assertTrue(self.old.exists())
        self.assertIn("you are inside it", result.stderr)


TEMPLATE_AGENTS = """# Rules, version 2

## Tool Bindings
| Role | Tool |
| --- | --- |
| Worker | DefaultTool |

New template text.

## Project Commands
| Purpose | Command |
| --- | --- |
| Format check | _not set_ |

Template text immediately before project rules.

## Project Rules
Starter project rules from the template.

## Tail
Template text immediately after project rules.
"""


def project_rules_section(text: str) -> str:
    """The ## Project Rules section, from its heading to the next ## heading."""
    heading = "## Project Rules\n"
    start = 0 if text.startswith(heading) else text.index("\n" + heading) + 1
    end = text.find("\n## ", start + len("## Project Rules"))
    return text[start:] if end < 0 else text[start:end + 1]


class Upgrade(TriforceTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.template = self.tmp / "template"
        files = {
            "scripts/triforce": "new script\n",
            ".codex/agents/reviewer.toml": "reviewer v2\n",
            ".agents/roles/planner.md": "planner v2\n",
            ".agents/roles/worker.md": "worker v2\n",
            ".agents/roles/reviewer.md": "reviewer role v2\n",
            ".agents/skills/spec-workflow/SKILL.md": "skill v2\n",
            ".github/workflows/ci.yml": "template ci\n",
            ".github/workflows/template-checks.yml": "template checks\n",
            ".triforce/TEMPLATE.md": "template_repo: owner/template\n",
            "docs/README.md": "template notes\n",
            "docs/review-lessons.md": "template lessons\n",
            "AGENTS.md": TEMPLATE_AGENTS,
        }
        for name, text in files.items():
            (self.template / name).parent.mkdir(parents=True, exist_ok=True)
            (self.template / name).write_text(text)
        (self.template / ".claude" / "skills").mkdir(parents=True)
        os.symlink("../../.agents/skills/spec-workflow", self.template / ".claude" / "skills" / "spec-workflow")
        git(self.template, "init", "-q")
        commit_all(self.template, "template")
        self.sha = git(self.template, "rev-parse", "--short", "HEAD")
        self.state["template_path"] = str(self.template)
        agents = AGENTS.format(unit="`true`").replace(
            "## Project Commands", "## Tool Bindings\n| Role | Tool |\n| --- | --- |\n| Worker | MyTool |\n\n## Project Commands")
        (self.repo / "AGENTS.md").write_text(agents)
        (self.repo / "docs").mkdir()
        (self.repo / "docs" / "README.md").write_text("project notes\n")
        (self.repo / "docs" / "review-lessons.md").write_text("project lessons\n")
        (self.repo / ".github" / "workflows").mkdir(parents=True)
        (self.repo / ".github" / "workflows" / "ci.yml").write_text("project ci\n")
        config = json.loads((self.repo / "triforce.json").read_text())
        (self.repo / "triforce.json").write_text(json.dumps({**config, "template": "owner/template"}))
        commit_all(self.repo, "project")
        git(self.repo, "push", "-q")

    def branch_file(self, name: str) -> str:
        return git(self.repo, "show", f"origin/{UPGRADE}:{name}")

    def test_opens_pull_request(self) -> None:
        result = self.run_tri("upgrade")
        self.assertOk(result)
        self.assertIn("pull/99", result.stdout)
        self.assertEqual(self.branch_file("scripts/triforce"), "new script")
        self.assertEqual(self.branch_file(".codex/agents/reviewer.toml"), "reviewer v2")
        self.assertEqual(self.branch_file(".agents/roles/planner.md"), "planner v2")
        self.assertEqual(self.branch_file(".agents/roles/worker.md"), "worker v2")
        self.assertEqual(self.branch_file(".agents/roles/reviewer.md"), "reviewer role v2")
        self.assertEqual(self.branch_file(".claude/skills/spec-workflow"), "../../.agents/skills/spec-workflow")
        self.assertEqual(self.branch_file("docs/README.md"), "project notes")
        self.assertEqual(self.branch_file("docs/review-lessons.md"), "project lessons")
        self.assertEqual(self.branch_file(".github/workflows/ci.yml"), "project ci")
        self.assertNotIn(".github/workflows/template-checks.yml",
                         git(self.repo, "ls-tree", "-r", "--name-only", f"origin/{UPGRADE}"))
        agents = self.branch_file("AGENTS.md")
        self.assertIn("New template text.", agents)
        self.assertIn("| Worker | MyTool |", agents)
        self.assertNotIn("DefaultTool", agents)
        self.assertIn("echo lint-ran", agents)
        self.assertIn("## Tail", agents)
        self.assertIn("Starter project rules from the template.", agents)
        self.assertGreater(agents.index("## Project Rules"), agents.index("## Project Commands"))
        self.assertNotIn(".triforce/TEMPLATE.md", git(self.repo, "ls-tree", "-r", "--name-only",
                                                       f"origin/{UPGRADE}"))
        [create] = [c["args"] for c in self.calls() if c["args"][:2] == ["pr", "create"]]
        body = create[create.index("--body") + 1]
        self.assertIn("`scripts/triforce`", body)
        self.assertIn(f"owner/template/blob/{self.sha}/.github/workflows/ci.yml", body)
        self.assertEqual(create[create.index("--base") + 1], "main")
        self.assertEqual(git(self.repo, "rev-parse", "--abbrev-ref", "HEAD"), "main")

    def test_upgrade_seeds_missing_review_lessons(self) -> None:
        git(self.repo, "rm", "-q", "docs/review-lessons.md")
        commit_all(self.repo, "pre-feature project")
        git(self.repo, "push", "-q")
        result = self.run_tri("upgrade")
        self.assertOk(result)
        self.assertEqual(self.branch_file("docs/review-lessons.md"), "template lessons")
        self.assertEqual(self.branch_file(".agents/roles/worker.md"), "worker v2")
        [create] = self.pr_creates()
        self.assertIn("`docs/review-lessons.md`", create[create.index("--body") + 1])

    def test_upgrade_keeps_empty_review_lessons(self) -> None:
        (self.repo / "docs" / "review-lessons.md").write_text("")
        commit_all(self.repo, "empty lessons")
        git(self.repo, "push", "-q")
        result = self.run_tri("upgrade")
        self.assertOk(result)
        self.assertEqual(self.branch_file("docs/review-lessons.md"), "")

    def test_upgrade_stops_when_review_lessons_path_is_ignored(self) -> None:
        git(self.repo, "rm", "-q", "docs/review-lessons.md")
        (self.repo / ".gitignore").write_text("docs/review-lessons.md\n")
        commit_all(self.repo, "ignore lessons path")
        git(self.repo, "push", "-q")
        result = self.run_tri("upgrade")
        self.assert_first_upgrade_clean_at_base(result)
        self.assertIn("ignored files", result.stderr)
        self.assertIn("docs/review-lessons.md", result.stderr)

    def test_upgrade_stops_when_review_lessons_path_is_a_folder(self) -> None:
        git(self.repo, "rm", "-q", "docs/review-lessons.md")
        (self.repo / "docs" / "review-lessons.md").mkdir()
        (self.repo / "docs" / "review-lessons.md" / "notes.txt").write_text("keep\n")
        commit_all(self.repo, "lessons path is a folder")
        git(self.repo, "push", "-q")
        result = self.run_tri("upgrade")
        self.assert_first_upgrade_clean_at_base(result)
        self.assertIn("not a file", result.stderr)
        self.assertEqual(self.pr_creates(), [])

    def pr_creates(self) -> list[list[str]]:
        return [c["args"] for c in self.calls() if c["args"][:2] == ["pr", "create"]]

    def new_template_commit(self) -> str:
        (self.template / "scripts" / "triforce").write_text("newer script\n")
        commit_all(self.template, "template v3")
        self.sha = git(self.template, "rev-parse", "--short", "HEAD")
        return self.sha

    def pr_edits(self) -> list[list[str]]:
        return [c["args"] for c in self.calls() if c["args"][:2] == ["pr", "edit"] and "--title" in c["args"]]

    def pr_body_edits(self) -> list[list[str]]:
        return [c["args"] for c in self.calls() if c["args"][:2] == ["pr", "edit"] and "--body" in c["args"]]

    def upgrade_path(self) -> Path:
        return self.tmp / "app.worktrees" / "triforce" / "upgrade"

    def git_optional(self, cwd: Path, *args: str) -> str:
        result = subprocess.run(
            ["git", "-c", "user.name=test", "-c", "user.email=test@example.com", *args],
            cwd=cwd, capture_output=True, text=True, env=git_env())
        return result.stdout if result.returncode == 0 else ""

    def refusal_path(self) -> Path:
        path = self.upgrade_path()
        return path if path.exists() else self.repo

    def snapshot(self, path: Path) -> dict:
        files = {}
        if path.exists():
            for item in path.rglob("*"):
                if item.name == ".git" or ".git" in item.parts:
                    continue
                rel = item.relative_to(path).as_posix()
                info = item.lstat()
                if item.is_symlink():
                    files[rel] = ("link", os.readlink(item), info.st_mode)
                elif item.is_file():
                    files[rel] = ("file", item.read_bytes(), info.st_mode)
                elif item.is_dir():
                    files[rel] = ("dir", info.st_mode)
        worktree = path.exists() and (path / ".git").exists()
        return {
            "head": self.git_optional(path, "rev-parse", "HEAD").strip() if worktree else "",
            "origin": self.git_optional(self.repo, "ls-remote", "origin", f"refs/heads/{UPGRADE}").strip(),
            "repo_head": git(self.repo, "rev-parse", "HEAD"),
            "status": self.git_optional(path, "status", "--porcelain", "-z", "--untracked-files=all") if worktree else "",
            "ignored": self.git_optional(path, "status", "--porcelain", "-z", "--ignored", "-uall") if worktree else "",
            "index": self.git_optional(path, "ls-files", "-s", "-z") if worktree else "",
            "files": files,
        }

    def assert_first_upgrade_clean_at_base(self, result: subprocess.CompletedProcess) -> None:
        self.assertEqual(result.returncode, 1, result.stderr + result.stdout)
        path = self.upgrade_path()
        self.assertTrue(path.exists(), result.stderr + result.stdout)
        base = git(self.repo, "rev-parse", "main")
        self.assertEqual(git(path, "rev-parse", "HEAD"), base)
        self.assertEqual(git(path, "status", "--porcelain", "-z", "--untracked-files=all"), "")
        self.assertEqual(git(path, "diff", "--cached", "--name-only"), "")
        self.assertEqual(git(path, "write-tree"), git(self.repo, "rev-parse", "main^{tree}"))
        self.assertEqual(git(self.repo, "rev-parse", "HEAD"), git(self.repo, "rev-parse", "main"))
        self.assertEqual(self.pr_creates(), [])
        self.assertEqual([c["args"] for c in self.calls() if c["args"][:2] == ["pr", "edit"]], [])

    def assert_refused_unchanged(self, path: Path, before: dict, result: subprocess.CompletedProcess) -> None:
        self.assertEqual(result.returncode, 1, result.stderr + result.stdout)
        self.assertEqual(self.snapshot(path), before)
        self.assertEqual(self.pr_creates(), [])
        self.assertEqual([c["args"] for c in self.calls() if c["args"][:2] == ["pr", "edit"]], [])

    def test_open_upgrade_gets_a_new_commit(self) -> None:
        self.assertOk(self.run_tri("upgrade"))
        self.state["open_prs"] = [{"headRefName": UPGRADE, "number": 99, "url": "https://github.com/owner/app/pull/99"}]
        sha = self.new_template_commit()
        result = self.run_tri("upgrade")
        self.assertOk(result)
        self.assertIn("Pushed owner/template@" + sha + " to https://github.com/owner/app/pull/99", result.stdout)
        self.assertIn("review it again", result.stdout)
        self.assertEqual(len(self.pr_creates()), 1)
        [edit] = self.pr_edits()
        self.assertEqual(edit[2], "99")
        self.assertIn(sha, edit[edit.index("--title") + 1])
        self.assertEqual(self.branch_file("scripts/triforce"), "newer script")
        self.assertEqual(git(self.repo, "rev-list", "--count", f"origin/main..origin/{UPGRADE}"), "2")

    def test_open_upgrade_found_among_many_pull_requests(self) -> None:
        self.assertOk(self.run_tri("upgrade"))
        others = [{"headRefName": f"feat/{n}-x", "number": n, "url": f"https://github.com/owner/app/pull/{n}"}
                  for n in range(1, 60)]
        self.state["open_prs"] = others + [{"headRefName": UPGRADE, "number": 99,
                                            "url": "https://github.com/owner/app/pull/99"}]
        self.new_template_commit()
        result = self.run_tri("upgrade")
        self.assertOk(result)
        self.assertIn("pull/99", result.stdout)
        self.assertEqual(len(self.pr_creates()), 1)

    def test_start_removes_merged_upgrade_worktree(self) -> None:
        self.assertOk(self.run_tri("upgrade"))
        path = self.tmp / "app.worktrees" / "triforce" / "upgrade"
        self.state["merged_prs"] = [{"headRefName": UPGRADE, "headRefOid": git(path, "rev-parse", "HEAD")}]
        self.state["issues"]["7"]["body"] = "Spec: specs/widget/"
        (self.repo / "specs" / "widget").mkdir(parents=True, exist_ok=True)
        result = self.run_tri("start", "7")
        self.assertOk(result)
        self.assertIn(f"Removed merged worktree {path}", result.stdout)
        self.assertFalse(path.exists())

    def test_open_upgrade_without_template_change(self) -> None:
        self.assertOk(self.run_tri("upgrade"))
        self.state["open_prs"] = [{"headRefName": UPGRADE, "number": 99, "url": "https://github.com/owner/app/pull/99"}]
        result = self.run_tri("upgrade")
        self.assertOk(result)
        self.assertIn("nothing to add", result.stdout)
        self.assertEqual(self.pr_edits(), [])

    def test_open_upgrade_on_older_branch_name(self) -> None:
        self.assertOk(self.run_tri("upgrade"))
        git(self.repo, "worktree", "remove", str(self.tmp / "app.worktrees" / "triforce" / "upgrade"))
        git(self.repo, "branch", "-D", UPGRADE)
        git(self.repo, "push", "-q", "origin", f"origin/{UPGRADE}:refs/heads/{UPGRADE}-abc1234", f":{UPGRADE}")
        self.state["open_prs"] = [{"headRefName": f"{UPGRADE}-abc1234", "number": 98,
                                   "url": "https://github.com/owner/app/pull/98"}]
        self.new_template_commit()
        result = self.run_tri("upgrade")
        self.assertOk(result)
        self.assertIn("pull/98", result.stdout)
        self.assertEqual(git(self.repo, "show", f"origin/{UPGRADE}-abc1234:scripts/triforce"), "newer script")

    def test_resumes_after_failed_pull_request(self) -> None:
        self.state["pr_create_fails"] = True
        failed = self.run_tri("upgrade")
        self.assertEqual(failed.returncode, 1)
        self.assertIn("network error", failed.stderr)
        self.state["pr_create_fails"] = False
        result = self.run_tri("upgrade")
        self.assertOk(result)
        self.assertIn("Continuing", result.stdout)
        self.assertIn("pull/99", result.stdout)
        self.assertEqual(self.branch_file("scripts/triforce"), "new script")
        self.assertEqual(git(self.repo, "rev-list", "--count", f"origin/main..origin/{UPGRADE}"), "1")

    def test_resumes_after_failed_push(self) -> None:
        git(self.repo, "remote", "set-url", "--push", "origin", str(self.tmp / "missing.git"))
        self.assertEqual(self.run_tri("upgrade").returncode, 1)
        git(self.repo, "remote", "set-url", "--push", "origin", str(self.origin))
        result = self.run_tri("upgrade")
        self.assertOk(result)
        self.assertIn("Continuing", result.stdout)
        self.assertEqual(self.branch_file("scripts/triforce"), "new script")

    def failed_upgrade(self) -> Path:
        self.state["pr_create_fails"] = True
        self.assertEqual(self.run_tri("upgrade").returncode, 1)
        self.state["pr_create_fails"] = False
        self.log.unlink()
        return self.tmp / "app.worktrees" / "triforce" / "upgrade"

    def test_resume_keeps_untracked_file(self) -> None:
        path = self.failed_upgrade()
        (path / "notes.txt").write_text("mine\n")
        before = self.snapshot(path)
        result = self.run_tri("upgrade")
        self.assert_refused_unchanged(path, before, result)
        self.assertIn("uncommitted or untracked files", result.stderr)
        self.assertEqual((path / "notes.txt").read_text(), "mine\n")

    def test_resume_keeps_owner_commits(self) -> None:
        path = self.failed_upgrade()
        (path / "scripts" / "triforce").write_text("owner tweak\n")
        commit_all(path, "Keep my tweak")
        git(path, "push", "-q")
        before = self.snapshot(path)
        result = self.run_tri("upgrade")
        self.assert_refused_unchanged(path, before, result)
        self.assertIn("commits upgrade did not make (Keep my tweak)", result.stderr)
        self.assertIn("Open a pull request for the branch", result.stderr)
        self.assertIn("reopen its closed one", result.stderr)
        self.assertEqual((path / "scripts" / "triforce").read_text(), "owner tweak\n")

    def test_resume_stops_when_remote_diverged(self) -> None:
        path = self.failed_upgrade()
        other = self.tmp / "other"
        git(self.tmp, "clone", "-q", "--branch", UPGRADE, str(self.origin), str(other))
        (other / "remote.txt").write_text("x\n")
        commit_all(other, "remote work")
        git(other, "push", "-q")
        (path / "local.txt").write_text("y\n")
        commit_all(path, "Upgrade Triforce files from local")
        before = self.snapshot(path)
        result = self.run_tri("upgrade")
        self.assert_refused_unchanged(path, before, result)
        self.assertIn("diverged", result.stderr)

    def test_resume_takes_remote_branch_without_local_copy(self) -> None:
        path = self.failed_upgrade()
        git(self.repo, "worktree", "remove", "--force", str(path))
        git(self.repo, "branch", "-D", UPGRADE)
        result = self.run_tri("upgrade")
        self.assertOk(result)
        self.assertIn("Continuing", result.stdout)
        self.assertEqual(len(self.pr_creates()), 1)

    def merge_upgrade_into_main(self) -> None:
        git(self.repo, "merge", "-q", "--ff-only", f"origin/{UPGRADE}")
        git(self.repo, "push", "-q")

    def test_up_to_date_retry_keeps_ignored_files(self) -> None:
        path = self.failed_upgrade()
        (self.repo / ".git" / "info" / "exclude").write_text("notes.txt\n")
        (path / "notes.txt").write_text("mine\n")
        self.merge_upgrade_into_main()
        result = self.run_tri("upgrade")
        self.assertOk(result)
        self.assertIn("Up to date", result.stdout)
        self.assertIn("holds ignored files (notes.txt)", result.stdout)
        self.assertEqual((path / "notes.txt").read_text(), "mine\n")
        self.assertEqual(self.pr_creates(), [])

    def test_up_to_date_retry_removes_only_local_copy(self) -> None:
        path = self.failed_upgrade()
        self.merge_upgrade_into_main()
        result = self.run_tri("upgrade")
        self.assertOk(result)
        self.assertIn("still on origin", result.stdout)
        self.assertFalse(path.exists())
        self.assertNotEqual(git(self.repo, "ls-remote", "origin", UPGRADE), "")

    def test_folder_with_ignored_files_is_not_replaced(self) -> None:
        tri = load_triforce()
        root = self.tmp / "wt"
        folder = root / ".claude" / "skills" / "spec-workflow"
        folder.mkdir(parents=True)
        git(root, "init", "-q")
        (folder / "SKILL.md").write_text("tracked\n")
        commit_all(root, "folder")
        (root / ".git" / "info" / "exclude").write_text("local.md\n")
        (folder / "local.md").write_text("mine\n")
        link = self.tmp / "link"
        os.symlink("../../.agents/skills/spec-workflow", link)
        with self.assertRaises(tri.Fail) as caught:
            tri.copy_file(link, folder, root)
        self.assertIn("holds ignored files", str(caught.exception))
        self.assertEqual((folder / "local.md").read_text(), "mine\n")

    def test_copy_file_refuses_folder_destination(self) -> None:
        tri = load_triforce()
        root = self.tmp / "wt"
        folder = root / "docs" / "triforce.md"
        folder.mkdir(parents=True)
        git(root, "init", "-q")
        (folder / "keep.txt").write_text("tracked\n")
        commit_all(root, "folder")
        (root / ".git" / "info" / "exclude").write_text("triforce.md\n")
        ignored = folder / "triforce.md"
        ignored.write_text("mine\n")
        source = self.tmp / "triforce.md"
        source.write_text("template\n")
        with self.assertRaises(tri.Fail) as caught:
            tri.copy_file(source, folder, root)
        self.assertIn("that path is a folder", str(caught.exception))
        self.assertEqual(ignored.read_text(), "mine\n")
        self.assertEqual((folder / "keep.txt").read_text(), "tracked\n")

    def test_copy_file_refuses_file_as_parent_folder(self) -> None:
        tri = load_triforce()
        root = self.tmp / "wt"
        root.mkdir()
        git(root, "init", "-q")
        (root / "scripts").write_text("not a folder\n")
        commit_all(root, "file")
        source = self.tmp / "triforce"
        source.write_text("template\n")
        with self.assertRaises(tri.Fail) as caught:
            tri.copy_file(source, root / "scripts" / "triforce", root)
        self.assertIn("is not a folder", str(caught.exception))
        self.assertEqual((root / "scripts").read_text(), "not a folder\n")

    def test_retry_never_merges_over_ignored_files(self) -> None:
        path = self.failed_upgrade()
        (self.repo / ".git" / "info" / "exclude").write_text("later.txt\n")
        (path / "later.txt").write_text("mine\n")
        (self.repo / "later.txt").write_text("tracked on main\n")
        git(self.repo, "add", "-f", "later.txt")
        git(self.repo, "commit", "-q", "-m", "later main change")
        git(self.repo, "push", "-q")
        result = self.run_tri("upgrade")
        self.assertOk(result)
        self.assertEqual((path / "later.txt").read_text(), "mine\n")
        [create] = self.pr_creates()
        self.assertNotIn("later.txt", create[create.index("--body") + 1])

    def test_ignored_file_where_upgrade_writes(self) -> None:
        path = self.failed_upgrade()
        (self.repo / ".git" / "info" / "exclude").write_text("opencode.jsonc\n")
        (path / "opencode.jsonc").write_text("mine\n")
        (self.template / "opencode.jsonc").write_text("{}\n")
        commit_all(self.template, "add opencode")
        before = self.snapshot(path)
        result = self.run_tri("upgrade")
        self.assert_refused_unchanged(path, before, result)
        self.assertIn("ignored files", result.stderr)
        self.assertEqual((path / "opencode.jsonc").read_text(), "mine\n")

    def upgrade_worktree(self) -> Path:
        path = self.tmp / "app.worktrees" / "triforce" / "upgrade"
        path.parent.mkdir(parents=True, exist_ok=True)
        git(self.repo, "worktree", "add", "--quiet", "--no-track", "-b", UPGRADE, str(path), "main")
        return path

    def test_folder_destination_keeps_ignored_descendant(self) -> None:
        docs = self.repo / "docs" / "triforce.md"
        docs.mkdir(parents=True)
        (docs / "keep.txt").write_text("tracked\n")
        commit_all(self.repo, "docs folder")
        git(self.repo, "push", "-q")
        (self.template / "docs").mkdir(exist_ok=True)
        (self.template / "docs" / "triforce.md").write_text("template guide\n")
        commit_all(self.template, "template docs")
        path = self.upgrade_worktree()
        (self.repo / ".git" / "info" / "exclude").write_text("docs/triforce.md/triforce.md\n")
        ignored = path / "docs" / "triforce.md" / "triforce.md"
        ignored.write_text("OWNER SECRET\n")
        before = self.snapshot(path)
        result = self.run_tri("upgrade")
        self.assert_refused_unchanged(path, before, result)
        self.assertTrue("ignored files" in result.stderr or "that path is a folder" in result.stderr,
                        result.stderr)
        self.assertEqual(ignored.read_text(), "OWNER SECRET\n")
        self.assertEqual((path / "docs" / "triforce.md" / "keep.txt").read_text(), "tracked\n")

    def test_folder_destination_stops_upgrade(self) -> None:
        docs = self.repo / "docs" / "triforce.md"
        docs.mkdir(parents=True)
        (docs / "keep.txt").write_text("tracked\n")
        commit_all(self.repo, "docs folder")
        git(self.repo, "push", "-q")
        (self.template / "docs").mkdir(exist_ok=True)
        (self.template / "docs" / "triforce.md").write_text("template guide\n")
        commit_all(self.template, "template docs")
        result = self.run_tri("upgrade")
        self.assert_first_upgrade_clean_at_base(result)
        self.assertIn("that path is a folder", result.stderr)
        path = self.upgrade_path()
        self.assertEqual((path / "docs" / "triforce.md" / "keep.txt").read_text(), "tracked\n")
        self.assertFalse((path / "scripts" / "triforce").exists()
                         and (path / "scripts" / "triforce").read_text() == "new script\n")

    def test_ignored_upgrade_path_is_still_committed(self) -> None:
        (self.repo / ".gitignore").write_text("docs/triforce.md\n")
        commit_all(self.repo, "ignore guide")
        git(self.repo, "push", "-q")
        (self.template / "docs").mkdir(exist_ok=True)
        (self.template / "docs" / "triforce.md").write_text("template guide\n")
        commit_all(self.template, "template docs")
        result = self.run_tri("upgrade")
        self.assertOk(result)
        self.assertEqual(self.branch_file("docs/triforce.md"), "template guide")
        [create] = self.pr_creates()
        self.assertIn("`docs/triforce.md`", create[create.index("--body") + 1])

    def test_ignored_sibling_survives_when_shipped_file_is_staged(self) -> None:
        (self.repo / ".gitignore").write_text("docs/\n")
        commit_all(self.repo, "ignore docs")
        git(self.repo, "push", "-q")
        (self.template / "docs").mkdir(exist_ok=True)
        (self.template / "docs" / "triforce.md").write_text("template guide\n")
        commit_all(self.template, "template docs")
        path = self.upgrade_worktree()
        (path / "docs").mkdir(exist_ok=True)
        (path / "docs" / "notes.txt").write_text("owner notes\n")
        result = self.run_tri("upgrade")
        self.assertOk(result)
        self.assertEqual(self.branch_file("docs/triforce.md"), "template guide")
        self.assertEqual((path / "docs" / "notes.txt").read_text(), "owner notes\n")
        self.assertNotIn("docs/notes.txt", git(self.repo, "ls-tree", "-r", "--name-only", f"origin/{UPGRADE}"))

    def assert_linked_file_survives(self, name: str, target: Path) -> None:
        original = (self.repo / name).read_text()
        target.write_text(original)
        (self.repo / name).unlink()
        os.symlink(target, self.repo / name)
        commit_all(self.repo, f"link {name}")
        git(self.repo, "push", "-q")
        result = self.run_tri("upgrade")
        self.assert_first_upgrade_clean_at_base(result)
        self.assertIn(f"{name} is a symlink", result.stderr)
        self.assertEqual(target.read_text(), original)
        self.assertTrue((self.upgrade_path() / name).is_symlink())

    def test_upgrade_stops_when_agents_md_links_outside(self) -> None:
        self.assert_linked_file_survives("AGENTS.md", self.tmp / "outside-agents.md")

    def test_upgrade_stops_when_config_links_outside(self) -> None:
        original = '{"board": null, "template": "owner/other"}\n'
        target = self.tmp / "outside-config.json"
        target.write_text(original)
        (self.repo / "triforce.json").unlink()
        os.symlink(target, self.repo / "triforce.json")
        commit_all(self.repo, "link triforce.json")
        git(self.repo, "push", "-q")
        result = self.run_tri("upgrade", "--from", "owner/template")
        self.assert_first_upgrade_clean_at_base(result)
        self.assertIn("triforce.json is a symlink", result.stderr)
        self.assertEqual(target.read_text(), original)
        self.assertTrue((self.upgrade_path() / "triforce.json").is_symlink())

    def test_upgrade_stops_when_agents_md_links_inside(self) -> None:
        self.assert_linked_file_survives("AGENTS.md", self.repo / "CLAUDE.md")

    def test_first_upgrade_invalid_agents_stops_before_writing(self) -> None:
        (self.repo / "AGENTS.md").write_bytes(b"\xff\xfe not utf-8\n")
        commit_all(self.repo, "invalid agents")
        git(self.repo, "push", "-q")
        result = self.run_tri("upgrade")
        self.assert_first_upgrade_clean_at_base(result)
        self.assertIn("not valid UTF-8", result.stderr)
        self.assertNotIn("Traceback", result.stderr)

    def test_first_upgrade_invalid_template_agents_stops_before_writing(self) -> None:
        (self.template / "AGENTS.md").write_bytes(b"\xff\xfe template\n")
        commit_all(self.template, "invalid template agents")
        result = self.run_tri("upgrade")
        self.assert_first_upgrade_clean_at_base(result)
        self.assertIn("not valid UTF-8", result.stderr)
        self.assertNotIn("Traceback", result.stderr)

    def test_upgrade_stops_when_scripts_is_a_symlink(self) -> None:
        (self.template / "scripts" / "triforce").write_text("template script\n")
        commit_all(self.template, "template script")
        path = self.upgrade_worktree()
        owner = self.tmp / "owner-scripts"
        owner.mkdir()
        script = owner / "triforce"
        script.write_text("OWNER SCRIPT\n")
        os.symlink(owner, path / "scripts")
        (self.repo / ".git" / "info" / "exclude").write_text("scripts\n")
        before = self.snapshot(path)
        result = self.run_tri("upgrade")
        self.assert_refused_unchanged(path, before, result)
        self.assertIn("symlink", result.stderr)
        self.assertEqual(script.read_text(), "OWNER SCRIPT\n")

    def test_upgrade_stops_when_docs_symlink_would_seed_review_lessons(self) -> None:
        git(self.repo, "rm", "-q", "docs/review-lessons.md")
        git(self.repo, "rm", "-q", "docs/README.md")
        commit_all(self.repo, "no docs")
        git(self.repo, "push", "-q")
        path = self.upgrade_worktree()
        owner = self.tmp / "owner-docs"
        owner.mkdir()
        lessons = owner / "review-lessons.md"
        lessons.write_text("OWNER LESSONS\n")
        os.symlink(owner, path / "docs")
        (self.repo / ".git" / "info" / "exclude").write_text("docs\n")
        before = self.snapshot(path)
        result = self.run_tri("upgrade")
        self.assert_refused_unchanged(path, before, result)
        self.assertIn("symlink", result.stderr)
        self.assertEqual(lessons.read_text(), "OWNER LESSONS\n")

    def test_upgrade_stops_when_ignored_guide_uses_a_case_alias(self) -> None:
        probe = self.tmp / "CaseProbe"
        probe.write_text("x")
        insensitive = (self.tmp / "caseprobe").exists()
        probe.unlink()
        if not insensitive:
            self.skipTest("case-insensitive filesystem required")
        (self.template / "docs").mkdir(exist_ok=True)
        (self.template / "docs" / "triforce.md").write_text("template guide\n")
        commit_all(self.template, "template docs")
        path = self.upgrade_worktree()
        guide = path / "docs" / "TRIFORCE.md"
        guide.write_text("OWNER GUIDE\n")
        (self.repo / ".git" / "info" / "exclude").write_text("docs/TRIFORCE.md\n")
        before = self.snapshot(path)
        result = self.run_tri("upgrade")
        self.assert_refused_unchanged(path, before, result)
        self.assertIn("ignored files", result.stderr)
        self.assertEqual(guide.read_text(), "OWNER GUIDE\n")

    def test_upgrade_stops_when_ignored_review_lessons_uses_a_case_alias(self) -> None:
        probe = self.tmp / "CaseProbe"
        probe.write_text("x")
        insensitive = (self.tmp / "caseprobe").exists()
        probe.unlink()
        if not insensitive:
            self.skipTest("case-insensitive filesystem required")
        git(self.repo, "rm", "-q", "docs/review-lessons.md")
        commit_all(self.repo, "no lessons")
        git(self.repo, "push", "-q")
        path = self.upgrade_worktree()
        lessons = path / "docs" / "REVIEW-LESSONS.md"
        lessons.write_text("OWNER LESSONS\n")
        (self.repo / ".git" / "info" / "exclude").write_text("docs/REVIEW-LESSONS.md\n")
        before = self.snapshot(path)
        result = self.run_tri("upgrade")
        self.assert_refused_unchanged(path, before, result)
        self.assertIn("ignored files", result.stderr)
        self.assertEqual(lessons.read_text(), "OWNER LESSONS\n")

    def test_path_occupied_matches_case_alias_on_disk(self) -> None:
        tri = load_triforce()
        root = self.tmp / "case-root"
        root.mkdir()
        alias = root / ".GITHOOKS"
        alias.mkdir()
        hook = alias / "pre-commit"
        hook.write_text("OWNER HOOK\n")
        occupied = tri.path_occupied(root, ".githooks/pre-commit", ".GITHOOKS/pre-commit")
        if tri.directory_case_insensitive(root):
            self.assertTrue(occupied)
            self.assertEqual(tri.resolve_disk_path(root, ".githooks/pre-commit"), hook)
        else:
            self.assertFalse(occupied)
            self.assertIsNone(tri.resolve_disk_path(root, ".githooks/pre-commit"))
        self.assertEqual(hook.read_text(), "OWNER HOOK\n")

    def test_copy_file_refuses_symlink_ancestor(self) -> None:
        tri = load_triforce()
        root = self.tmp / "wt"
        root.mkdir()
        owner = self.tmp / "linked-docs"
        owner.mkdir()
        guide = owner / "triforce.md"
        guide.write_text("OWNER GUIDE\n")
        os.symlink(owner, root / "docs")
        source = self.tmp / "triforce.md"
        source.write_text("template\n")
        with self.assertRaises(tri.Fail) as caught:
            tri.copy_file(source, root / "docs" / "triforce.md", root)
        self.assertIn("symlink", str(caught.exception))
        self.assertEqual(guide.read_text(), "OWNER GUIDE\n")

    def test_up_to_date(self) -> None:
        for name in ("scripts/triforce", ".codex/agents/reviewer.toml",
                     ".agents/roles/planner.md", ".agents/roles/worker.md",
                     ".agents/roles/reviewer.md", ".agents/skills/spec-workflow/SKILL.md"):
            (self.repo / name).parent.mkdir(parents=True, exist_ok=True)
            (self.repo / name).write_text((self.template / name).read_text())
        (self.repo / ".claude" / "skills").mkdir(parents=True)
        os.symlink("../../.agents/skills/spec-workflow", self.repo / ".claude" / "skills" / "spec-workflow")
        agents = (self.repo / "AGENTS.md").read_text()
        tri = load_triforce()
        (self.repo / "AGENTS.md").write_text(tri.merge_agents(TEMPLATE_AGENTS, agents))
        commit_all(self.repo, "already upgraded")
        git(self.repo, "push", "-q")
        result = self.run_tri("upgrade")
        self.assertOk(result)
        self.assertIn(f"Up to date with owner/template@{self.sha}", result.stdout)
        self.assertIn("ci.yml differs", result.stdout)
        self.assertEqual(git(self.repo, "branch", "--list", "triforce/*"), "")

    def test_from_overrides_config(self) -> None:
        (self.repo / "triforce.json").write_text('{"board": null}')
        commit_all(self.repo, "no template")
        git(self.repo, "push", "-q")
        before = self.snapshot(self.repo)
        refused = self.run_tri("upgrade")
        self.assert_refused_unchanged(self.repo, before, refused)
        self.assertFalse(self.upgrade_path().exists())
        self.assertIn("--from", refused.stderr)
        self.assertOk(self.run_tri("upgrade", "--from", "owner/template"))
        self.assertEqual(json.loads(self.branch_file("triforce.json"))["template"], "owner/template")

    def test_refuses_in_template(self) -> None:
        (self.repo / ".triforce").mkdir()
        (self.repo / ".triforce" / "TEMPLATE.md").write_text("template_repo: owner/app\n")
        before = self.snapshot(self.repo)
        result = self.run_tri("upgrade")
        self.assert_refused_unchanged(self.repo, before, result)
        self.assertFalse(self.upgrade_path().exists())
        self.assertIn("template repository", result.stderr)

    def test_upgrade_leaves_template_checks_workflow(self) -> None:
        path = self.repo / ".github" / "workflows" / "template-checks.yml"
        path.write_text("keep me\n")
        commit_all(self.repo, "project template checks")
        git(self.repo, "push", "-q")
        result = self.run_tri("upgrade")
        self.assertOk(result)
        self.assertEqual(self.branch_file(".github/workflows/template-checks.yml"), "keep me")

    def write_project_agents(self, extra: str) -> str:
        agents = (self.repo / "AGENTS.md").read_text() + extra
        (self.repo / "AGENTS.md").write_text(agents)
        commit_all(self.repo, "project agents")
        git(self.repo, "push", "-q")
        return agents

    def test_keeps_project_rules_byte_for_byte(self) -> None:
        rules = (
            "## Project Rules\n"
            "Keep these rules.\n"
            "\n"
            "### Safety\n"
            "Do not delete owner files.\n"
            "\n"
            "| Rule | Limit |\n"
            "| --- | --- |\n"
            "| writes | feature branches |\n"
            "\n"
            "\n"
        )
        original = self.write_project_agents("\n" + rules)
        result = self.run_tri("upgrade")
        self.assertOk(result)
        merged = self.branch_file("AGENTS.md")
        self.assertEqual(project_rules_section(merged), project_rules_section(original))
        self.assertEqual(project_rules_section(merged), rules)

    def test_template_text_around_project_rules_is_kept(self) -> None:
        self.write_project_agents(
            "\nProject text immediately before project rules.\n\n"
            "## Project Rules\n"
            "Project-owned rules.\n"
        )
        result = self.run_tri("upgrade")
        self.assertOk(result)
        merged = self.branch_file("AGENTS.md")
        self.assertIn("Template text immediately before project rules.", merged)
        self.assertIn("Template text immediately after project rules.", merged)
        self.assertNotIn("Project text immediately before project rules.", merged)
        self.assertIn("Project-owned rules.", merged)
        self.assertNotIn("Starter project rules from the template.", merged)
        before, _, after = merged.partition("## Project Rules\n")
        self.assertTrue(before.endswith("Template text immediately before project rules.\n\n"))
        self.assertIn("## Tail\nTemplate text immediately after project rules.", after)

    def test_missing_project_rules_gets_starter_section(self) -> None:
        result = self.run_tri("upgrade")
        self.assertOk(result)
        merged = self.branch_file("AGENTS.md")
        self.assertEqual(project_rules_section(merged), project_rules_section(TEMPLATE_AGENTS))
        self.assertGreater(merged.index("## Project Rules"), merged.index("## Project Commands"))
        self.assertLess(merged.index("## Project Rules"), merged.index("## Tail"))

    def test_keeps_tool_bindings_and_project_commands(self) -> None:
        result = self.run_tri("upgrade")
        self.assertOk(result)
        merged = self.branch_file("AGENTS.md")
        self.assertIn("| Worker | MyTool |", merged)
        self.assertNotIn("DefaultTool", merged)
        self.assertIn("echo lint-ran", merged)
        self.assertNotIn("| Format check | _not set_ |", merged)

    def test_legacy_tool_bindings_gain_role_file_column(self) -> None:
        template_agents = TEMPLATE_AGENTS.replace(
            "| Role | Tool |\n| --- | --- |\n| Worker | DefaultTool |\n",
            "| Role | Tool | Role file | Role profile | Spec gate hook |\n"
            "| --- | --- | --- | --- | --- |\n"
            "| Planner | Claude Code | `.agents/roles/planner.md` | `.claude/agents/tpo.md` | `.claude/settings.json` |\n"
            "| Worker | OpenCode | `.agents/roles/worker.md` | `.opencode/agents/worker.md` | `.opencode/plugins/spec-gate.js` |\n"
            "| Reviewer | Codex | `.agents/roles/reviewer.md` | `.codex/agents/reviewer.toml` | `.codex/hooks.json` |\n",
        )
        (self.template / "AGENTS.md").write_text(template_agents)
        commit_all(self.template, "template with role file column")
        legacy = (
            "## Tool Bindings\n"
            "| Role | Tool | Role profile | Spec gate hook |\n"
            "| --- | --- | --- | --- |\n"
            "| Planner | Claude Code | `.claude/agents/tpo.md` | `.claude/settings.json` |\n"
            "| Worker | Cursor | `.custom/worker.md` | `.custom/gate.js` |\n"
            "| Reviewer | Codex | `.codex/agents/reviewer.toml` | `.codex/hooks.json` |\n"
        )
        agents = (self.repo / "AGENTS.md").read_text().replace(
            "## Tool Bindings\n| Role | Tool |\n| --- | --- |\n| Worker | MyTool |\n",
            legacy,
        )
        (self.repo / "AGENTS.md").write_text(agents)
        commit_all(self.repo, "legacy tool bindings")
        git(self.repo, "push", "-q")
        result = self.run_tri("upgrade")
        self.assertOk(result)
        merged = self.branch_file("AGENTS.md")
        self.assertIn("| Role | Tool | Role file | Role profile | Spec gate hook |", merged)
        self.assertIn("| Worker | Cursor | `.agents/roles/worker.md` | `.custom/worker.md` | `.custom/gate.js` |", merged)
        self.assertNotIn("| Role | Tool | Role profile | Spec gate hook |", merged)
        self.assertNotIn("| Worker | OpenCode |", merged)

    def branch_bytes(self, name: str) -> bytes:
        result = subprocess.run(
            ["git", "show", f"origin/{UPGRADE}:{name}"],
            cwd=self.repo, check=True, capture_output=True,
        )
        return result.stdout

    def test_fenced_heading_does_not_end_project_rules(self) -> None:
        rules = (
            "## Project Rules\n"
            "Keep these rules.\n"
            "\n"
            "```md\n"
            "## Sample\n"
            "```\n"
            "\n"
            "Still a project rule.\n"
        )
        self.write_project_agents("\n" + rules)
        result = self.run_tri("upgrade")
        self.assertOk(result)
        merged = self.branch_file("AGENTS.md")
        self.assertIn(rules, merged)
        start = merged.index("## Project Rules\n")
        end = merged.index("## Tail", start)
        self.assertEqual(merged[start:end], rules)
        self.assertLess(merged.index("Still a project rule."), merged.index("## Tail"))

    def test_keeps_project_rules_crlf_bytes(self) -> None:
        rules = (
            b"## Project Rules\r\n"
            b"Keep CRLF rules.\r\n"
            b"\r\n"
            b"### Safety\r\n"
            b"Do not delete owner files.\r\n"
            b"\r\n"
        )
        agents = (self.repo / "AGENTS.md").read_bytes() + b"\n" + rules
        (self.repo / "AGENTS.md").write_bytes(agents)
        commit_all(self.repo, "crlf project rules")
        git(self.repo, "push", "-q")
        result = self.run_tri("upgrade")
        self.assertOk(result)
        merged = self.branch_bytes("AGENTS.md")
        start = merged.index(b"## Project Rules\r\n")
        end = merged.index(b"## Tail", start)
        self.assertEqual(merged[start:end], rules)
        self.assertIn(b"\r\n", merged[start:end])

    def test_project_rules_without_final_newline_keeps_following_heading(self) -> None:
        agents = (self.repo / "AGENTS.md").read_text() + "\n## Project Rules\nKeep this."
        (self.repo / "AGENTS.md").write_text(agents)
        commit_all(self.repo, "project rules without newline")
        git(self.repo, "push", "-q")
        result = self.run_tri("upgrade")
        self.assertOk(result)
        merged = self.branch_file("AGENTS.md")
        self.assertIn("Keep this.", merged)
        self.assertNotIn("Keep this.## Tail", merged)
        self.assertIn("Keep this.\n## Tail", merged)
        self.assertIn("Template text immediately after project rules.", merged)


OPEN_UPGRADE_PR = {"headRefName": UPGRADE, "number": 99, "url": "https://github.com/owner/app/pull/99"}


class UpgradeReviewedPR(Upgrade):
    def mark_open(self, branch: str = UPGRADE, **extra) -> None:
        self.state["open_prs"] = [{**OPEN_UPGRADE_PR, "headRefName": branch, **extra}]

    def open_reviewed_upgrade(self) -> Path:
        self.assertOk(self.run_tri("upgrade"))
        self.mark_open()
        self.log.unlink()
        return self.upgrade_path()

    def push_branch_edit(self, path: Path, message: str) -> None:
        commit_all(path, message)
        git(path, "push", "-q")

    def template_commit(self, message: str) -> str:
        commit_all(self.template, message)
        self.sha = git(self.template, "rev-parse", "--short", "HEAD")
        return git(self.template, "rev-parse", "HEAD")

    def test_r3_head_equals_new_writes_nothing(self) -> None:
        path = self.open_reviewed_upgrade()
        self.new_template_commit()
        (path / "scripts" / "triforce").write_text("newer script\n")
        self.push_branch_edit(path, "Match the new script")
        result = self.run_tri("upgrade")
        self.assertOk(result)
        self.assertEqual(self.branch_file("scripts/triforce"), "newer script")
        self.assertEqual(git(self.repo, "log", "-1", "--format=%s", f"origin/{UPGRADE}"), "Match the new script")

    def test_r3_head_equals_old_writes_new(self) -> None:
        self.open_reviewed_upgrade()
        sha = self.new_template_commit()
        result = self.run_tri("upgrade")
        self.assertOk(result)
        self.assertEqual(self.branch_file("scripts/triforce"), "newer script")
        self.assertIn(sha, result.stdout)

    def test_r3_old_equals_new_keeps_branch_edit(self) -> None:
        path = self.open_reviewed_upgrade()
        (path / ".codex" / "agents" / "reviewer.toml").write_text("project reviewer\n")
        self.push_branch_edit(path, "Keep reviewer settings")
        (self.template / "scripts" / "triforce").write_text("newer script\n")
        self.template_commit("template script only")
        result = self.run_tri("upgrade")
        self.assertOk(result)
        self.assertEqual(self.branch_file(".codex/agents/reviewer.toml"), "project reviewer")
        self.assertEqual(self.branch_file("scripts/triforce"), "newer script")
        self.assertIn("Kept edits made on this branch", result.stdout)
        self.assertIn(".codex/agents/reviewer.toml", result.stdout)
        [edit] = self.pr_edits()
        body = edit[edit.index("--body") + 1]
        self.assertIn("Kept edits made on this branch", body)
        self.assertIn("`.codex/agents/reviewer.toml`", body)
        self.assertNotIn("every shared file matches", body.lower())

    def test_r3_conflict_when_both_changed(self) -> None:
        path = self.open_reviewed_upgrade()
        (path / ".codex" / "agents" / "reviewer.toml").write_text("project reviewer\n")
        self.push_branch_edit(path, "Keep reviewer settings")
        (self.template / ".codex" / "agents" / "reviewer.toml").write_text("reviewer v3\n")
        self.template_commit("template reviewer")
        before = self.snapshot(path)
        result = self.run_tri("upgrade")
        self.assert_refused_unchanged(path, before, result)
        self.assertIn(".codex/agents/reviewer.toml", result.stderr)
        self.assertIn("gh repo clone", result.stderr)
        self.assertNotIn("--no-verify", result.stderr)

    def test_r4_head_equals_new(self) -> None:
        path = self.open_reviewed_upgrade()
        new_agents = TEMPLATE_AGENTS.replace("New template text.", "Newer template text.")
        (self.template / "AGENTS.md").write_text(new_agents)
        self.template_commit("new agents")
        agents = git(path, "show", "HEAD:AGENTS.md")
        (path / "AGENTS.md").write_text(new_agents)
        self.push_branch_edit(path, "Match new AGENTS.md")
        result = self.run_tri("upgrade")
        self.assertOk(result)
        self.assertEqual(self.branch_bytes("AGENTS.md"), new_agents.encode())
        self.assertNotEqual(agents, new_agents)

    def test_r4_absent_at_head_writes_new_when_absent_in_old(self) -> None:
        git(self.template, "rm", "-q", "AGENTS.md")
        self.template_commit("template without agents")
        path = self.open_reviewed_upgrade()
        git(path, "rm", "-q", "AGENTS.md")
        self.push_branch_edit(path, "Drop AGENTS.md")
        (self.template / "AGENTS.md").write_text(TEMPLATE_AGENTS)
        self.template_commit("template ships agents")
        result = self.run_tri("upgrade")
        self.assertOk(result)
        self.assertIn("New template text.", self.branch_file("AGENTS.md"))

    def test_r4_absent_at_head_kept_when_old_equals_new(self) -> None:
        path = self.open_reviewed_upgrade()
        git(path, "rm", "-q", "AGENTS.md")
        self.push_branch_edit(path, "Drop AGENTS.md")
        (self.template / "scripts" / "triforce").write_text("newer script\n")
        self.template_commit("script only")
        result = self.run_tri("upgrade")
        self.assertOk(result)
        listing = git(self.repo, "ls-tree", f"origin/{UPGRADE}", "--", "AGENTS.md")
        self.assertEqual(listing, "")
        self.assertIn("AGENTS.md", result.stdout)

    def test_r4_absent_at_head_conflicts_when_template_changed(self) -> None:
        path = self.open_reviewed_upgrade()
        git(path, "rm", "-q", "AGENTS.md")
        self.push_branch_edit(path, "Drop AGENTS.md")
        (self.template / "AGENTS.md").write_text(TEMPLATE_AGENTS.replace("New template text.", "Changed."))
        self.template_commit("changed agents")
        before = self.snapshot(path)
        result = self.run_tri("upgrade")
        self.assert_refused_unchanged(path, before, result)
        self.assertIn("AGENTS.md", result.stderr)

    def test_r4_absent_in_old_conflicts(self) -> None:
        git(self.template, "rm", "-q", "AGENTS.md")
        self.template_commit("template without agents")
        path = self.open_reviewed_upgrade()
        (self.template / "AGENTS.md").write_text(TEMPLATE_AGENTS)
        self.template_commit("template ships agents")
        before = self.snapshot(path)
        result = self.run_tri("upgrade")
        self.assert_refused_unchanged(path, before, result)
        self.assertIn("AGENTS.md", result.stderr)

    def test_r4_kept_parts_are_merged(self) -> None:
        path = self.open_reviewed_upgrade()
        agents = (path / "AGENTS.md").read_text().replace("Starter project rules from the template.",
                                                          "Project rules stay.")
        if "## Project Rules\n" not in agents:
            agents += "\n## Project Rules\nProject rules stay.\n"
        else:
            agents = agents.replace(project_rules_section(agents),
                                    "## Project Rules\nProject rules stay.\n")
        (path / "AGENTS.md").write_text(agents)
        self.push_branch_edit(path, "Edit project rules")
        (self.template / "AGENTS.md").write_text(TEMPLATE_AGENTS.replace("New template text.", "Newer template text."))
        self.template_commit("newer agents")
        result = self.run_tri("upgrade")
        self.assertOk(result)
        merged = self.branch_file("AGENTS.md")
        self.assertIn("Newer template text.", merged)
        self.assertIn("Project rules stay.", merged)
        self.assertIn("| Worker | MyTool |", merged)

    def test_r4_old_equals_new_keeps_outside_edit(self) -> None:
        path = self.open_reviewed_upgrade()
        (path / "AGENTS.md").write_text((path / "AGENTS.md").read_text() + "\nBranch-only note.\n")
        self.push_branch_edit(path, "Edit AGENTS.md outside kept parts")
        (self.template / "scripts" / "triforce").write_text("newer script\n")
        self.template_commit("script only")
        result = self.run_tri("upgrade")
        self.assertOk(result)
        self.assertIn("Branch-only note.", self.branch_file("AGENTS.md"))
        self.assertIn("AGENTS.md", result.stdout)

    def test_r4_outside_edit_conflicts_when_template_changed(self) -> None:
        path = self.open_reviewed_upgrade()
        (path / "AGENTS.md").write_text((path / "AGENTS.md").read_text() + "\nBranch-only note.\n")
        self.push_branch_edit(path, "Edit AGENTS.md outside kept parts")
        (self.template / "AGENTS.md").write_text(TEMPLATE_AGENTS.replace("New template text.", "Newer template text."))
        self.template_commit("newer agents")
        before = self.snapshot(path)
        result = self.run_tri("upgrade")
        self.assert_refused_unchanged(path, before, result)
        self.assertIn("AGENTS.md", result.stderr)

    def test_r2_closed_pull_request_refuses_foreign_commits(self) -> None:
        path = self.open_reviewed_upgrade()
        (path / "README.md").write_text("review note\n")
        self.push_branch_edit(path, "Review note")
        self.state["open_prs"] = []
        before = self.snapshot(path)
        result = self.run_tri("upgrade")
        self.assert_refused_unchanged(path, before, result)
        self.assertIn("Review note", result.stderr)
        self.assertIn("Open a pull request for the branch", result.stderr)

    def test_fork_pull_request_is_ignored(self) -> None:
        path = self.open_reviewed_upgrade()
        (path / "README.md").write_text("review note\n")
        self.push_branch_edit(path, "Review note")
        self.mark_open(isCrossRepository=True)
        before = self.snapshot(path)
        result = self.run_tri("upgrade")
        self.assert_refused_unchanged(path, before, result)
        self.assertIn("commits upgrade did not make", result.stderr)

    def test_r6_no_upgrade_commit(self) -> None:
        path = self.upgrade_worktree()
        (path / "scripts").mkdir(exist_ok=True)
        (path / "scripts" / "triforce").write_text("manual\n")
        commit_all(path, "Manual upgrade")
        git(path, "push", "-q", "-u", "origin", UPGRADE)
        self.mark_open()
        before = self.snapshot(path)
        result = self.run_tri("upgrade")
        self.assert_refused_unchanged(path, before, result)
        self.assertIn("none is an upgrade commit", result.stderr)

    def test_r6_missing_old_template(self) -> None:
        path = self.open_reviewed_upgrade()
        git(path, "commit", "--amend", "-q", "-m",
            "Upgrade Triforce files from owner/template@deadbeefdeadbeefdeadbeefdeadbeefdeadbeef")
        git(path, "push", "-q", "--force")
        before = self.snapshot(path)
        result = self.run_tri("upgrade")
        self.assert_refused_unchanged(path, before, result)
        self.assertIn("cannot be resolved", result.stderr)

    def test_r6_from_names_a_different_template(self) -> None:
        path = self.open_reviewed_upgrade()
        other = self.tmp / "other-template"
        shutil.copytree(self.template, other, ignore=shutil.ignore_patterns(".git"))
        git(other, "init", "-q")
        (other / "scripts" / "triforce").write_text("other template\n")
        commit_all(other, "other template")
        self.state["template_path"] = str(other)
        before = self.snapshot(path)
        result = self.run_tri("upgrade", "--from", "owner/other")
        self.assert_refused_unchanged(path, before, result)
        self.assertIn("cannot be resolved", result.stderr)

    def test_r10_ahead_behind_and_diverged(self) -> None:
        path = self.open_reviewed_upgrade()
        (path / "README.md").write_text("ahead\n")
        commit_all(path, "Local only")
        before = self.snapshot(path)
        ahead = self.run_tri("upgrade")
        self.assert_refused_unchanged(path, before, ahead)
        self.assertIn("ahead", ahead.stderr)
        self.assertIn("Push", ahead.stderr)
        git(path, "reset", "--hard", f"origin/{UPGRADE}")

        other = self.tmp / "other-clone"
        git(self.tmp, "clone", "-q", "--branch", UPGRADE, str(self.origin), str(other))
        (other / "README.md").write_text("behind\n")
        commit_all(other, "Remote only")
        git(other, "push", "-q")
        git(self.repo, "fetch", "-q", "origin")
        before = self.snapshot(path)
        behind = self.run_tri("upgrade")
        self.assert_refused_unchanged(path, before, behind)
        self.assertIn("behind", behind.stderr)
        self.assertIn("git merge --ff-only --no-overwrite-ignore origin/triforce/upgrade", behind.stderr)
        self.assertEqual((path / "README.md").read_text() if (path / "README.md").exists() else "", "")

        (path / "README.md").write_text("local diverge\n")
        commit_all(path, "Local diverge")
        before = self.snapshot(path)
        diverged = self.run_tri("upgrade")
        self.assert_refused_unchanged(path, before, diverged)
        self.assertIn("diverged", diverged.stderr)

    def test_invalid_config_stops_before_writing(self) -> None:
        path = self.open_reviewed_upgrade()
        (path / "triforce.json").write_text("{")
        self.push_branch_edit(path, "Break config")
        (self.template / "scripts" / "triforce").write_text("newer script\n")
        self.template_commit("newer script")
        before = self.snapshot(path)
        result = self.run_tri("upgrade")
        self.assert_refused_unchanged(path, before, result)
        self.assertIn("not valid JSON", result.stderr)
        self.assertEqual(self.branch_file("scripts/triforce"), "new script")

    def test_project_owned_files_are_left_alone(self) -> None:
        path = self.open_reviewed_upgrade()
        (path / "README.md").write_text("project readme\n")
        (path / "docs" / "review-lessons.md").write_text("branch lessons\n")
        self.push_branch_edit(path, "Project files")
        self.new_template_commit()
        result = self.run_tri("upgrade")
        self.assertOk(result)
        self.assertEqual(self.branch_file("README.md"), "project readme")
        self.assertEqual(self.branch_file("docs/review-lessons.md"), "branch lessons")

    def test_deleted_review_lessons_are_created_again(self) -> None:
        path = self.open_reviewed_upgrade()
        git(path, "rm", "-q", "docs/review-lessons.md")
        self.push_branch_edit(path, "Drop lessons")
        result = self.run_tri("upgrade")
        self.assertOk(result)
        self.assertEqual(self.branch_file("docs/review-lessons.md"), "template lessons")

    def test_deleted_owned_file_stays_deleted_when_template_unchanged(self) -> None:
        path = self.open_reviewed_upgrade()
        git(path, "rm", "-q", ".codex/agents/reviewer.toml")
        self.push_branch_edit(path, "Drop reviewer config")
        (self.template / "scripts" / "triforce").write_text("newer script\n")
        self.template_commit("script only")
        result = self.run_tri("upgrade")
        self.assertOk(result)
        self.assertEqual(git(self.repo, "ls-tree", f"origin/{UPGRADE}", "--", ".codex/agents/reviewer.toml"), "")

    def test_deleted_owned_file_conflicts_when_template_changed(self) -> None:
        path = self.open_reviewed_upgrade()
        git(path, "rm", "-q", ".codex/agents/reviewer.toml")
        self.push_branch_edit(path, "Drop reviewer config")
        (self.template / ".codex" / "agents" / "reviewer.toml").write_text("reviewer v3\n")
        self.template_commit("changed reviewer")
        before = self.snapshot(path)
        result = self.run_tri("upgrade")
        self.assert_refused_unchanged(path, before, result)
        self.assertIn(".codex/agents/reviewer.toml", result.stderr)

    def test_new_template_file_is_written_or_conflicts(self) -> None:
        self.open_reviewed_upgrade()
        (self.template / "opencode.jsonc").write_text("{}\n")
        self.template_commit("ship opencode")
        result = self.run_tri("upgrade")
        self.assertOk(result)
        self.assertEqual(self.branch_file("opencode.jsonc"), "{}")

    def test_new_template_file_conflicts_with_branch_file(self) -> None:
        path = self.open_reviewed_upgrade()
        (path / "opencode.jsonc").write_text("{ \"mine\": true }\n")
        self.push_branch_edit(path, "Add local opencode")
        (self.template / "opencode.jsonc").write_text("{}\n")
        self.template_commit("ship opencode")
        before = self.snapshot(path)
        result = self.run_tri("upgrade")
        self.assert_refused_unchanged(path, before, result)
        self.assertIn("opencode.jsonc", result.stderr)

    def test_template_stopped_shipping_file_is_left(self) -> None:
        self.open_reviewed_upgrade()
        git(self.template, "rm", "-q", ".codex/agents/reviewer.toml")
        self.template_commit("drop reviewer")
        result = self.run_tri("upgrade")
        self.assertOk(result)
        self.assertEqual(self.branch_file(".codex/agents/reviewer.toml"), "reviewer v2")

    def test_executable_bit_and_symlink_target_are_edits(self) -> None:
        path = self.open_reviewed_upgrade()
        script = path / "scripts" / "triforce"
        script.chmod(0o755)
        self.push_branch_edit(path, "Make script executable")
        (self.template / "scripts" / "triforce").write_text("newer script\n")
        self.template_commit("changed script")
        before = self.snapshot(path)
        result = self.run_tri("upgrade")
        self.assert_refused_unchanged(path, before, result)
        self.assertIn("scripts/triforce", result.stderr)


    def test_symlink_target_change_is_an_edit(self) -> None:
        path = self.open_reviewed_upgrade()
        link = path / ".claude" / "skills" / "spec-workflow"
        link.unlink()
        os.symlink("../../.agents/skills/other", link)
        self.push_branch_edit(path, "Retarget skill link")
        (self.template / ".claude" / "skills" / "spec-workflow").unlink()
        os.symlink("../../.agents/skills/changed", self.template / ".claude" / "skills" / "spec-workflow")
        self.template_commit("changed skill link")
        before = self.snapshot(path)
        result = self.run_tri("upgrade")
        self.assert_refused_unchanged(path, before, result)
        self.assertIn(".claude/skills/spec-workflow", result.stderr)

    def test_two_upgrades_keep_the_same_edit(self) -> None:
        path = self.open_reviewed_upgrade()
        (path / ".codex" / "agents" / "reviewer.toml").write_text("project reviewer\n")
        self.push_branch_edit(path, "Keep reviewer settings")
        (self.template / "scripts" / "triforce").write_text("newer script\n")
        self.template_commit("script v3")
        self.assertOk(self.run_tri("upgrade"))
        self.assertEqual(self.branch_file(".codex/agents/reviewer.toml"), "project reviewer")
        (self.template / ".agents" / "roles" / "worker.md").write_text("worker v3\n")
        self.template_commit("worker v3")
        result = self.run_tri("upgrade")
        self.assertOk(result)
        self.assertEqual(self.branch_file(".codex/agents/reviewer.toml"), "project reviewer")
        self.assertEqual(self.branch_file(".agents/roles/worker.md"), "worker v3")

    def test_merge_from_default_branch_is_allowed(self) -> None:
        path = self.open_reviewed_upgrade()
        (self.repo / "README.md").write_text("main readme\n")
        commit_all(self.repo, "main readme")
        git(self.repo, "push", "-q")
        git(path, "merge", "-q", "--no-overwrite-ignore", "origin/main")
        git(path, "push", "-q")
        self.new_template_commit()
        result = self.run_tri("upgrade")
        self.assertOk(result)
        self.assertEqual(self.branch_file("scripts/triforce"), "newer script")
        self.assertEqual(self.branch_file("README.md"), "main readme")

    def test_remote_only_branch_uses_the_same_rules(self) -> None:
        path = self.open_reviewed_upgrade()
        (path / ".codex" / "agents" / "reviewer.toml").write_text("project reviewer\n")
        self.push_branch_edit(path, "Keep reviewer settings")
        git(self.repo, "worktree", "remove", str(path))
        git(self.repo, "branch", "-D", UPGRADE)
        (self.template / "scripts" / "triforce").write_text("newer script\n")
        self.template_commit("script only")
        result = self.run_tri("upgrade")
        self.assertOk(result)
        self.assertEqual(self.branch_file(".codex/agents/reviewer.toml"), "project reviewer")

    def test_older_branch_name_keeps_review_edits(self) -> None:
        self.assertOk(self.run_tri("upgrade"))
        git(self.repo, "worktree", "remove", str(self.upgrade_path()))
        git(self.repo, "branch", "-D", UPGRADE)
        git(self.repo, "push", "-q", "origin", f"origin/{UPGRADE}:refs/heads/{UPGRADE}-abc1234", f":{UPGRADE}")
        other = self.tmp / "older"
        git(self.tmp, "clone", "-q", "--branch", f"{UPGRADE}-abc1234", str(self.origin), str(other))
        (other / ".codex" / "agents" / "reviewer.toml").write_text("project reviewer\n")
        commit_all(other, "Keep reviewer settings")
        git(other, "push", "-q")
        self.mark_open(f"{UPGRADE}-abc1234", number=98, url="https://github.com/owner/app/pull/98")
        (self.template / "scripts" / "triforce").write_text("newer script\n")
        self.template_commit("script only")
        result = self.run_tri("upgrade")
        self.assertOk(result)
        self.assertEqual(git(self.repo, "show", f"origin/{UPGRADE}-abc1234:.codex/agents/reviewer.toml"),
                         "project reviewer")

    def test_ref_selects_the_new_template(self) -> None:
        self.open_reviewed_upgrade()
        first = git(self.template, "rev-parse", "HEAD")
        self.new_template_commit()
        git(self.template, "tag", "older-template", first)
        result = self.run_tri("upgrade", "--ref", "older-template")
        self.assertOk(result)
        self.assertIn("nothing to add", result.stdout)

    def test_kept_edits_and_matching_template_make_no_commit(self) -> None:
        path = self.open_reviewed_upgrade()
        (path / ".codex" / "agents" / "reviewer.toml").write_text("project reviewer\n")
        self.push_branch_edit(path, "Keep reviewer settings")
        before = git(path, "rev-parse", "HEAD")
        result = self.run_tri("upgrade")
        self.assertOk(result)
        self.assertIn("nothing to add", result.stdout)
        self.assertIn("Kept edits made on this branch", result.stdout)
        self.assertEqual(git(path, "rev-parse", "HEAD"), before)
        [edit] = self.pr_body_edits()
        self.assertNotIn("--title", edit)
        body = edit[edit.index("--body") + 1]
        self.assertIn("Kept edits made on this branch", body)
        self.assertIn("`.codex/agents/reviewer.toml`", body)

    def test_crlf_project_rules_survive_a_reviewed_upgrade(self) -> None:
        path = self.open_reviewed_upgrade()
        rules = b"## Project Rules\r\nKeep CRLF rules.\r\n"
        text = (path / "AGENTS.md").read_bytes()
        start = text.index(b"## Project Rules")
        end = text.index(b"## Tail", start)
        (path / "AGENTS.md").write_bytes(text[:start] + rules + text[end:])
        self.push_branch_edit(path, "CRLF rules")
        (self.template / "AGENTS.md").write_text(TEMPLATE_AGENTS.replace(
            "Template text immediately before project rules.",
            "Changed text immediately before project rules."))
        self.template_commit("text before rules")
        result = self.run_tri("upgrade")
        self.assertOk(result)
        merged = self.branch_bytes("AGENTS.md")
        self.assertIn(rules, merged)
        self.assertIn(b"Changed text immediately before project rules.", merged)

    def test_template_change_inside_kept_section_keeps_project_text(self) -> None:
        path = self.open_reviewed_upgrade()
        agents = (path / "AGENTS.md").read_text().replace(
            project_rules_section((path / "AGENTS.md").read_text()),
            "## Project Rules\nProject-owned rules.\n")
        (path / "AGENTS.md").write_text(agents)
        self.push_branch_edit(path, "Project rules")
        (self.template / "AGENTS.md").write_text(TEMPLATE_AGENTS.replace(
            "Starter project rules from the template.", "Changed starter rules."))
        self.template_commit("changed starter rules")
        result = self.run_tri("upgrade")
        self.assertOk(result)
        merged = self.branch_file("AGENTS.md")
        self.assertIn("Project-owned rules.", merged)
        self.assertNotIn("Changed starter rules.", merged)

    def test_project_rules_without_final_newline_survive(self) -> None:
        last = TEMPLATE_AGENTS.split("## Tail")[0]
        (self.template / "AGENTS.md").write_text(last)
        self.template_commit("rules last")
        path = self.open_reviewed_upgrade()
        text = (path / "AGENTS.md").read_bytes()
        start = text.index(b"## Project Rules")
        (path / "AGENTS.md").write_bytes(text[:start] + b"## Project Rules\nKeep this.")
        self.push_branch_edit(path, "Rules without newline")
        (self.template / "AGENTS.md").write_text(last.replace(
            "Template text immediately before project rules.",
            "Changed text immediately before project rules."))
        self.template_commit("text before rules")
        result = self.run_tri("upgrade")
        self.assertOk(result)
        merged = self.branch_bytes("AGENTS.md")
        self.assertTrue(merged.endswith(b"## Project Rules\nKeep this."))
        self.assertIn(b"Changed text immediately before project rules.", merged)

    def test_renamed_kept_heading_is_an_outside_edit(self) -> None:
        path = self.open_reviewed_upgrade()
        (path / "AGENTS.md").write_text((path / "AGENTS.md").read_text().replace("## Project Rules",
                                                                                 "## House Rules"))
        self.push_branch_edit(path, "Rename kept heading")
        (self.template / "AGENTS.md").write_text(TEMPLATE_AGENTS.replace("New template text.", "Newer."))
        self.template_commit("newer agents")
        before = self.snapshot(path)
        result = self.run_tri("upgrade")
        self.assert_refused_unchanged(path, before, result)
        self.assertIn("AGENTS.md", result.stderr)

    def printed_commands(self, failed: subprocess.CompletedProcess) -> list[str]:
        return [line for line in failed.stderr.splitlines()
                if line.startswith("gh ") or line.startswith("git ")]

    def manual_env(self) -> dict:
        bindir = self.tmp / "bin"
        bindir.mkdir(exist_ok=True)
        gh = bindir / "gh"
        gh.write_text(f"#!/bin/sh\nexec {sys.executable} {FAKE_GH} \"$@\"\n")
        gh.chmod(0o755)
        (self.tmp / "state.json").write_text(json.dumps(self.state))
        return git_env({**GIT_IDENTITY, "PATH": f"{bindir}:{os.environ['PATH']}",
                        "FAKE_GH_STATE": str(self.tmp / "state.json"),
                        "FAKE_GH_LOG": str(self.log)})

    def unmerged_paths(self, path: Path) -> list[str]:
        listing = subprocess.run(
            ["git", "diff", "--name-only", "-z", "--diff-filter=U"],
            cwd=path, capture_output=True, env=git_env())
        return [name for name in listing.stdout.decode().split("\0") if name]

    def run_printed_manual_steps(self, path: Path, failed: subprocess.CompletedProcess,
                                 expected_unmerged: list[str] | None = None,
                                 resolved: dict[str, str] | None = None) -> None:
        commands = self.printed_commands(failed)
        self.assertTrue(commands, failed.stderr)
        self.assertNotIn(":(exclude)", failed.stderr)
        env = self.manual_env()
        expected = sorted(expected_unmerged or [])
        resolved = resolved or {}
        for command in commands:
            applied = subprocess.run(command, shell=True, cwd=path, env=env, capture_output=True, text=True)
            if "apply --3way" in command:
                unmerged = sorted(self.unmerged_paths(path))
                if applied.returncode != 0:
                    self.assertEqual(unmerged, expected, applied.stderr + applied.stdout + command)
                    self.assertTrue(expected, applied.stderr + applied.stdout + command)
                    for name in unmerged:
                        self.assertIn(name, resolved, name)
                        target = path / name
                        target.parent.mkdir(parents=True, exist_ok=True)
                        target.write_text(resolved[name])
                        git(path, "--literal-pathspecs", "add", "--", name)
                    continue
                self.assertEqual(applied.returncode, 0, applied.stderr + applied.stdout + command)
                self.assertEqual(unmerged, [])
                self.assertEqual(expected, [])
                continue
            self.assertEqual(applied.returncode, 0, applied.stderr + applied.stdout + command)

    def test_manual_steps_then_upgrade_reports_nothing_to_add(self) -> None:
        path = self.open_reviewed_upgrade()
        (path / ".codex" / "agents" / "reviewer.toml").write_text("project reviewer\n")
        self.push_branch_edit(path, "Keep reviewer settings")
        (self.template / ".codex" / "agents" / "reviewer.toml").write_text("reviewer v3\n")
        self.template_commit("template reviewer")
        failed = self.run_tri("upgrade")
        self.assertEqual(failed.returncode, 1)
        self.assertIn("fetch --no-tags", failed.stderr)
        self.assertIn("--literal-pathspecs", failed.stderr)
        self.run_printed_manual_steps(
            path, failed, expected_unmerged=[".codex/agents/reviewer.toml"],
            resolved={".codex/agents/reviewer.toml": "reviewer v3\n"})
        result = self.run_tri("upgrade")
        self.assertOk(result)
        self.assertIn("nothing to add", result.stdout)

    def test_manual_steps_with_older_ref(self) -> None:
        path = self.open_reviewed_upgrade()
        ancestor = git(self.template, "rev-parse", "HEAD")
        (self.template / "scripts" / "triforce").write_text("applied script\n")
        applied = self.template_commit("applied later")
        self.assertOk(self.run_tri("upgrade"))
        git(self.template, "tag", "ancestor-template", ancestor)
        (path / "scripts" / "triforce").write_text("branch script\n")
        self.push_branch_edit(path, "Keep branch script")
        failed = self.run_tri("upgrade", "--ref", "ancestor-template")
        self.assertEqual(failed.returncode, 1)
        self.assertIn(applied, failed.stderr)
        self.assertIn(ancestor, failed.stderr)
        self.run_printed_manual_steps(
            path, failed, expected_unmerged=["scripts/triforce"],
            resolved={"scripts/triforce": "new script\n"})
        result = self.run_tri("upgrade", "--ref", "ancestor-template")
        self.assertOk(result)
        self.assertIn("nothing to add", result.stdout)
        self.assertEqual(self.branch_file("scripts/triforce"), "new script")

    def test_manual_steps_keep_deletion_as_only_conflict(self) -> None:
        path = self.open_reviewed_upgrade()
        git(path, "rm", "-q", ".codex/agents/reviewer.toml")
        self.push_branch_edit(path, "Drop reviewer config")
        (self.template / ".codex" / "agents" / "reviewer.toml").write_text("reviewer v3\n")
        self.template_commit("changed reviewer")
        failed = self.run_tri("upgrade")
        self.assertEqual(failed.returncode, 1)
        self.assertNotIn("apply --3way", failed.stderr)
        self.assertIn("# git -C", failed.stderr)
        self.assertIn("checkout", failed.stderr)
        self.assertIn("--allow-empty", failed.stderr)
        self.run_printed_manual_steps(path, failed)
        self.assertEqual(git(self.repo, "ls-tree", f"origin/{UPGRADE}", "--", ".codex/agents/reviewer.toml"), "")
        self.assertTrue(git(self.repo, "log", "-1", "--format=%s", f"origin/{UPGRADE}").startswith(
            "Upgrade Triforce files from"))
        result = self.run_tri("upgrade")
        self.assertOk(result)
        self.assertIn("nothing to add", result.stdout)

    def test_manual_steps_deletion_alongside_another_conflict(self) -> None:
        path = self.open_reviewed_upgrade()
        git(path, "rm", "-q", ".codex/agents/reviewer.toml")
        (path / "scripts" / "triforce").write_text("branch script\n")
        self.push_branch_edit(path, "Drop reviewer and edit script")
        (self.template / ".codex" / "agents" / "reviewer.toml").write_text("reviewer v3\n")
        (self.template / "scripts" / "triforce").write_text("newer script\n")
        self.template_commit("changed reviewer and script")
        failed = self.run_tri("upgrade")
        self.assertEqual(failed.returncode, 1)
        self.assertIn(".codex/agents/reviewer.toml", failed.stderr)
        self.assertIn("scripts/triforce", failed.stderr)
        self.assertIn("apply --3way", failed.stderr)
        self.run_printed_manual_steps(
            path, failed, expected_unmerged=["scripts/triforce"],
            resolved={"scripts/triforce": "newer script\n"})
        self.assertEqual(self.branch_file("scripts/triforce"), "newer script")
        self.assertEqual(git(self.repo, "ls-tree", f"origin/{UPGRADE}", "--", ".codex/agents/reviewer.toml"), "")
        result = self.run_tri("upgrade")
        self.assertOk(result)
        self.assertIn("nothing to add", result.stdout)

    def test_conflict_lists_every_file(self) -> None:
        path = self.open_reviewed_upgrade()
        (path / ".codex" / "agents" / "reviewer.toml").write_text("project reviewer\n")
        (path / "scripts" / "triforce").write_text("branch script\n")
        self.push_branch_edit(path, "Edit two files")
        (self.template / ".codex" / "agents" / "reviewer.toml").write_text("reviewer v3\n")
        (self.template / "scripts" / "triforce").write_text("newer script\n")
        self.template_commit("changed two files")
        before = self.snapshot(path)
        result = self.run_tri("upgrade")
        self.assert_refused_unchanged(path, before, result)
        self.assertIn(".codex/agents/reviewer.toml", result.stderr)
        self.assertIn("scripts/triforce", result.stderr)

    def test_push_during_upgrade_does_not_overwrite_origin(self) -> None:
        self.open_reviewed_upgrade()
        other = self.tmp / "concurrent"
        git(self.tmp, "clone", "-q", "--branch", UPGRADE, str(self.origin), str(other))
        flag = self.tmp / "concurrent-pushed"
        hook = self.repo / ".git" / "hooks" / "pre-push"
        hook.parent.mkdir(parents=True, exist_ok=True)
        hook.write_text(
            "#!/bin/sh\n"
            "unset GIT_DIR GIT_WORK_TREE GIT_INDEX_FILE GIT_PREFIX\n"
            f"if [ ! -f {shlex.quote(str(flag))} ]; then\n"
            f"  touch {shlex.quote(str(flag))}\n"
            f"  git -C {shlex.quote(str(other))} -c user.name=test -c user.email=test@example.com "
            "commit --allow-empty -q -m concurrent\n"
            f"  git -C {shlex.quote(str(other))} push -q\n"
            "fi\n")
        hook.chmod(0o755)
        self.new_template_commit()
        result = self.run_tri("upgrade")
        self.assertNotEqual(result.returncode, 0, result.stderr + result.stdout)
        git(self.repo, "fetch", "-q", "origin")
        self.assertEqual(git(self.repo, "log", "-1", "--format=%s", f"origin/{UPGRADE}"), "concurrent")
        self.assertNotIn('git("push", "--force"', (ROOT / "scripts" / "triforce").read_text())
        self.assertNotIn("push --force", (ROOT / "scripts" / "triforce").read_text())
        again = self.run_tri("upgrade")
        self.assertEqual(again.returncode, 1)
        self.assertTrue("behind" in again.stderr or "diverged" in again.stderr, again.stderr)

    def test_quoted_and_unicode_paths_are_written(self) -> None:
        self.open_reviewed_upgrade()
        (self.template / ".codex" / "é.toml").write_text("unicode\n")
        (self.template / ".codex" / 'quote".toml').write_text("quoted\n")
        (self.template / "scripts" / "triforce").write_text("newer script\n")
        self.template_commit("special paths")
        result = self.run_tri("upgrade")
        self.assertOk(result)
        listing = git(self.repo, "ls-tree", "-r", "--name-only", "-z", f"origin/{UPGRADE}")
        names = listing.split("\0")
        self.assertIn(".codex/é.toml", names)
        self.assertIn('.codex/quote".toml', names)
        self.assertEqual(self.branch_file(".codex/é.toml"), "unicode")
        self.assertEqual(git(self.repo, "show", f'origin/{UPGRADE}:.codex/quote".toml'), "quoted")

    def test_ignored_replacement_at_kept_deletion_does_not_block(self) -> None:
        path = self.open_reviewed_upgrade()
        git(path, "rm", "-q", ".codex/agents/reviewer.toml")
        self.push_branch_edit(path, "Drop reviewer config")
        (self.repo / ".git" / "info" / "exclude").write_text(".codex/agents/reviewer.toml\n")
        replacement = path / ".codex" / "agents" / "reviewer.toml"
        replacement.parent.mkdir(parents=True, exist_ok=True)
        replacement.write_text("ignored replacement\n")
        (self.template / "scripts" / "triforce").write_text("newer script\n")
        self.template_commit("script only")
        result = self.run_tri("upgrade")
        self.assertOk(result)
        self.assertEqual(self.branch_file("scripts/triforce"), "newer script")
        self.assertEqual(replacement.read_text(), "ignored replacement\n")
        self.assertEqual(git(self.repo, "ls-tree", f"origin/{UPGRADE}", "--", ".codex/agents/reviewer.toml"), "")
        ignored = git(path, "status", "--porcelain", "--ignored", "--", ".codex/agents/reviewer.toml")
        self.assertTrue(ignored.startswith("!!"), ignored)

    def test_missing_config_is_created_on_first_upgrade(self) -> None:
        git(self.repo, "rm", "-q", "triforce.json")
        commit_all(self.repo, "no config")
        git(self.repo, "push", "-q")
        result = self.run_tri("upgrade", "--from", "owner/template")
        self.assertOk(result)
        self.assertEqual(json.loads(self.branch_file("triforce.json"))["template"], "owner/template")

    def test_missing_config_is_created_on_existing_branch(self) -> None:
        path = self.open_reviewed_upgrade()
        git(path, "rm", "-q", "triforce.json")
        self.push_branch_edit(path, "Drop config")
        (self.template / "scripts" / "triforce").write_text("newer script\n")
        self.template_commit("newer script")
        result = self.run_tri("upgrade")
        self.assertOk(result)
        self.assertEqual(json.loads(self.branch_file("triforce.json"))["template"], "owner/template")
        self.assertEqual(self.branch_file("scripts/triforce"), "newer script")

    def test_invalid_utf8_config_stops_before_writing(self) -> None:
        path = self.open_reviewed_upgrade()
        (path / "triforce.json").write_bytes(b"\xff\xfe not utf-8")
        self.push_branch_edit(path, "Break config encoding")
        (self.template / "scripts" / "triforce").write_text("newer script\n")
        self.template_commit("newer script")
        before = self.snapshot(path)
        result = self.run_tri("upgrade")
        self.assert_refused_unchanged(path, before, result)
        self.assertIn("not valid UTF-8", result.stderr)

    def test_renamed_template_is_allowed_when_sha_resolves(self) -> None:
        self.open_reviewed_upgrade()
        sha = self.new_template_commit()
        result = self.run_tri("upgrade", "--from", "owner/renamed")
        self.assertOk(result)
        self.assertEqual(self.branch_file("scripts/triforce"), "newer script")
        self.assertIn(sha, result.stdout)

    def test_manual_steps_leave_file_new_template_stopped_shipping(self) -> None:
        path = self.open_reviewed_upgrade()
        (path / "scripts" / "triforce").write_text("branch script\n")
        self.push_branch_edit(path, "Edit script")
        git(self.template, "rm", "-q", ".codex/agents/reviewer.toml")
        (self.template / "scripts" / "triforce").write_text("newer script\n")
        self.template_commit("drop reviewer and change script")
        failed = self.run_tri("upgrade")
        self.assertEqual(failed.returncode, 1)
        self.assertIn("scripts/triforce", failed.stderr)
        self.assertNotIn(".codex/agents/reviewer.toml", " ".join(self.printed_commands(failed)))
        self.run_printed_manual_steps(
            path, failed, expected_unmerged=["scripts/triforce"],
            resolved={"scripts/triforce": "newer script\n"})
        self.assertEqual(self.branch_file(".codex/agents/reviewer.toml"), "reviewer v2")
        self.assertEqual(self.branch_file("scripts/triforce"), "newer script")
        result = self.run_tri("upgrade")
        self.assertOk(result)
        self.assertIn("nothing to add", result.stdout)

    def test_manual_steps_leave_deleted_file_new_template_stopped_shipping(self) -> None:
        path = self.open_reviewed_upgrade()
        git(path, "rm", "-q", ".codex/agents/reviewer.toml")
        (path / "scripts" / "triforce").write_text("branch script\n")
        self.push_branch_edit(path, "Drop reviewer and edit script")
        git(self.template, "rm", "-q", ".codex/agents/reviewer.toml")
        (self.template / "scripts" / "triforce").write_text("newer script\n")
        self.template_commit("drop reviewer and change script")
        failed = self.run_tri("upgrade")
        self.assertEqual(failed.returncode, 1)
        self.assertNotIn("checkout", failed.stderr)
        self.run_printed_manual_steps(
            path, failed, expected_unmerged=["scripts/triforce"],
            resolved={"scripts/triforce": "newer script\n"})
        self.assertEqual(git(self.repo, "ls-tree", f"origin/{UPGRADE}", "--", ".codex/agents/reviewer.toml"), "")
        result = self.run_tri("upgrade")
        self.assertOk(result)
        self.assertIn("nothing to add", result.stdout)

    def test_manual_steps_new_file_conflicts_with_branch_file(self) -> None:
        path = self.open_reviewed_upgrade()
        (path / "opencode.jsonc").write_text("{ \"mine\": true }\n")
        self.push_branch_edit(path, "Add local opencode")
        (self.template / "opencode.jsonc").write_text("{}\n")
        self.template_commit("ship opencode")
        failed = self.run_tri("upgrade")
        self.assertEqual(failed.returncode, 1)
        self.assertIn("opencode.jsonc", failed.stderr)
        self.run_printed_manual_steps(
            path, failed, expected_unmerged=["opencode.jsonc"],
            resolved={"opencode.jsonc": "{}\n"})
        self.assertEqual(self.branch_file("opencode.jsonc"), "{}")
        result = self.run_tri("upgrade")
        self.assertOk(result)
        self.assertIn("nothing to add", result.stdout)

    def test_ignored_agents_symlink_at_kept_deletion_does_not_block(self) -> None:
        path = self.open_reviewed_upgrade()
        git(path, "rm", "-q", "AGENTS.md")
        self.push_branch_edit(path, "Drop AGENTS.md")
        (self.repo / ".git" / "info" / "exclude").write_text("AGENTS.md\n")
        outside = self.tmp / "outside-agents.md"
        outside.write_text("ignored agents\n")
        os.symlink(outside, path / "AGENTS.md")
        (self.template / "scripts" / "triforce").write_text("newer script\n")
        self.template_commit("script only")
        result = self.run_tri("upgrade")
        self.assertOk(result)
        self.assertEqual(self.branch_file("scripts/triforce"), "newer script")
        self.assertTrue((path / "AGENTS.md").is_symlink())
        self.assertEqual(outside.read_text(), "ignored agents\n")
        self.assertEqual(git(self.repo, "ls-tree", f"origin/{UPGRADE}", "--", "AGENTS.md"), "")

    def test_bracket_path_does_not_stage_ignored_sibling(self) -> None:
        path = self.open_reviewed_upgrade()
        (self.repo / ".git" / "info" / "exclude").write_text(".codex/profile1.toml\n")
        sibling = path / ".codex" / "profile1.toml"
        sibling.write_text("ignored sibling\n")
        (self.template / ".codex" / "profile[1].toml").write_text("bracket\n")
        self.template_commit("ship bracket path")
        result = self.run_tri("upgrade")
        self.assertOk(result)
        listing = git(self.repo, "ls-tree", "-r", "--name-only", "-z", f"origin/{UPGRADE}").split("\0")
        self.assertIn(".codex/profile[1].toml", listing)
        self.assertNotIn(".codex/profile1.toml", listing)
        self.assertEqual(
            git(self.repo, "--literal-pathspecs", "show", f"origin/{UPGRADE}:.codex/profile[1].toml"),
            "bracket")
        self.assertEqual(sibling.read_text(), "ignored sibling\n")

    def test_pushed_revert_keeps_open_pull_request_worktree(self) -> None:
        path = self.open_reviewed_upgrade()
        upgrade_commit = git(path, "rev-parse", "HEAD")
        git(path, "revert", "--no-edit", upgrade_commit)
        git(path, "push", "-q")
        before = git(path, "rev-parse", "HEAD")
        result = self.run_tri("upgrade")
        self.assertOk(result)
        self.assertTrue(path.exists())
        self.assertEqual(git(path, "rev-parse", "HEAD"), before)
        self.assertIn("nothing to add", result.stdout)
        self.assertIn("Kept edits made on this branch", result.stdout)
        [edit] = self.pr_body_edits()
        self.assertNotIn("--title", edit)
        body = edit[edit.index("--body") + 1]
        self.assertIn("Kept edits made on this branch", body)

    def test_open_pr_ref_back_to_base_pushes_and_keeps_worktree(self) -> None:
        self.assertOk(self.run_tri("upgrade"))
        self.merge_upgrade_into_main()
        git(self.template, "tag", "v1")
        (self.template / "scripts" / "triforce").write_text("newer script\n")
        self.template_commit("newer template")
        self.assertOk(self.run_tri("upgrade"))
        self.mark_open()
        path = self.upgrade_path()
        before = git(self.repo, "rev-parse", f"origin/{UPGRADE}")
        self.log.unlink()
        result = self.run_tri("upgrade", "--ref", "v1")
        self.assertOk(result)
        after = git(self.repo, "rev-parse", f"origin/{UPGRADE}")
        self.assertNotEqual(after, before)
        [edit] = self.pr_edits()
        self.assertIn("--title", edit)
        self.assertIn("--body", edit)
        self.assertTrue(path.exists())
        self.assertEqual(git(self.repo, "rev-parse", "--verify", UPGRADE), after)

    def test_docs_no_longer_say_any_foreign_commit_stops_upgrade(self) -> None:
        docs = (ROOT / "docs" / "triforce.md").read_text()
        self.assertNotIn("commits `upgrade` did not make, or ignored files", docs)
        self.assertIn("Kept edits made on this branch", docs)
        usage = self.run_tri("upgrade", "--help")
        self.assertIn("edit made on the branch is kept", usage.stdout + usage.stderr)
        source = (ROOT / "scripts" / "triforce").read_text()
        self.assertIn("an edit made on the branch is kept when", source)


class Check(TriforceTestCase):
    def test_fast_runs_set_commands(self) -> None:
        result = self.run_tri("check", "fast")
        self.assertOk(result)
        self.assertIn("lint-ran", result.stdout)
        self.assertIn("3 run, 0 not set", result.stdout)

    def test_failure_reported(self) -> None:
        (self.repo / "AGENTS.md").write_text(AGENTS.format(unit="`false`"))
        result = self.run_tri("check", "fast")
        self.assertEqual(result.returncode, 1)
        self.assertIn("FAILED: unit tests (fast)", result.stderr)

    def test_not_set_is_skipped(self) -> None:
        (self.repo / "AGENTS.md").write_text(AGENTS.format(unit="_not set_"))
        result = self.run_tri("check", "fast", env={"GITHUB_ACTIONS": "true"})
        self.assertOk(result)
        self.assertIn("unit tests (fast): not set", result.stdout)
        self.assertIn("::warning::", result.stdout)

    def test_setup_with_nothing_set(self) -> None:
        self.assertIn("0 run, 1 not set", self.run_tri("check", "setup").stdout)

    def test_template_agents_md_parses(self) -> None:
        shutil.copy(ROOT / "AGENTS.md", self.repo / "AGENTS.md")
        result = self.run_tri("check", "full")
        self.assertOk(result)
        self.assertIn("0 run, 3 not set", result.stdout)


class CI(TriforceTestCase):
    def test_pass(self) -> None:
        self.assertOk(self.run_tri("ci", "12"))

    def test_fail(self) -> None:
        self.state.update(checks_output="build\tfail", checks_rc=1)
        self.assertEqual(self.run_tri("ci", "12").returncode, 1)

    def test_no_checks(self) -> None:
        self.state.update(checks_output="no checks reported on the 'x' branch", checks_rc=1)
        result = self.run_tri("ci", "12")
        self.assertEqual(result.returncode, 1)
        self.assertIn("No CI checks", result.stderr)


class Review(TriforceTestCase):
    HEAD = "abcdef1234567890"

    def setUp(self) -> None:
        super().setUp()
        self.state["head"] = self.HEAD

    def test_approve_posts_review_and_label(self) -> None:
        comments = self.tmp / "comments.json"
        comments.write_text(json.dumps([{"path": "src/a.py", "line": 3, "body": "nit"}]))
        result = self.run_tri("review", "12", "--verdict", "approve", "--sha", "abcdef1",
                              "--body-file", "-", "--comments", str(comments), stdin="Looks good.\n")
        self.assertOk(result)
        [post] = [c for c in self.calls() if c["args"][:3] == ["api", "--method", "POST"]]
        payload = json.loads(post["stdin"])
        self.assertEqual(payload["event"], "COMMENT")
        self.assertEqual(payload["commit_id"], self.HEAD)
        self.assertTrue(payload["body"].endswith(f"Verdict: APPROVE\nReviewed head: {self.HEAD}"))
        self.assertEqual(payload["comments"][0]["side"], "RIGHT")
        [edit] = [c["args"] for c in self.calls() if c["args"][:2] == ["pr", "edit"]]
        self.assertEqual(edit[edit.index("--add-label") + 1], "review-approved")
        self.assertEqual(edit[edit.index("--remove-label") + 1], "review-changes")

    def test_changes_label(self) -> None:
        self.assertOk(self.run_tri("review", "12", "--verdict", "changes", "--sha", self.HEAD,
                                   "--body-file", "-", stdin="Fix it."))
        [edit] = [c["args"] for c in self.calls() if c["args"][:2] == ["pr", "edit"]]
        self.assertEqual(edit[edit.index("--add-label") + 1], "review-changes")

    def test_stale_sha_refused(self) -> None:
        result = self.run_tri("review", "12", "--verdict", "approve", "--sha", "1234567",
                              "--body-file", "-", stdin="ok")
        self.assertEqual(result.returncode, 1)
        self.assertIn("Review the new commits", result.stderr)
        self.assertFalse([c for c in self.calls() if c["args"][0] == "api" and "POST" in c["args"]])

    def test_empty_body_refused(self) -> None:
        result = self.run_tri("review", "12", "--verdict", "approve", "--sha", self.HEAD,
                              "--body-file", "-", stdin="  ")
        self.assertIn("empty", result.stderr)

    def test_ensure_labels_creates_gate(self) -> None:
        self.assertOk(self.run_tri("review", "12", "--verdict", "approve", "--sha", self.HEAD,
                                   "--body-file", "-", stdin="Looks good.\n"))
        created = [c["args"][2] for c in self.calls() if c["args"][:2] == ["label", "create"]]
        self.assertIn("gate", created)
        [listing] = [c["args"] for c in self.calls() if c["args"][:2] == ["label", "list"]]
        self.assertIn("--limit", listing)

    def test_review_concurrent_gate_create_still_sets_verdict_label(self) -> None:
        self.state["label_create_race"] = "gate"
        result = self.run_tri("review", "12", "--verdict", "approve", "--sha", self.HEAD,
                              "--body-file", "-", stdin="Looks good.\n")
        self.assertOk(result)
        listings = [c["args"] for c in self.calls() if c["args"][:2] == ["label", "list"]]
        self.assertGreaterEqual(len(listings), 2)
        [edit] = [c["args"] for c in self.calls() if c["args"][:2] == ["pr", "edit"]]
        self.assertEqual(edit[edit.index("--add-label") + 1], "review-approved")

    def test_gate_create_failure_is_preserved_when_label_still_absent(self) -> None:
        self.state["label_create_error"] = "gate"
        self.state["label_create_error_message"] = "label gate create exploded"
        result = self.run_tri("review", "12", "--verdict", "approve", "--sha", self.HEAD,
                              "--body-file", "-", stdin="Looks good.\n")
        self.assertEqual(result.returncode, 1)
        self.assertIn("label gate create exploded", result.stderr)
        self.assertFalse([c for c in self.calls() if c["args"][:2] == ["pr", "edit"]])

    def posted_review(self) -> bool:
        return any(c["args"][:3] == ["api", "--method", "POST"] for c in self.calls())

    def added_labels(self) -> list[str]:
        names = []
        for call in self.calls():
            args = call["args"]
            if args[:2] == ["pr", "edit"] and "--add-label" in args:
                names.append(args[args.index("--add-label") + 1])
        return names

    def test_approve_refuses_when_head_moves_before_label(self) -> None:
        moved = "bbbbbbbbbbbbbbbb"
        self.state["pr_view_heads"] = [self.HEAD, moved]
        self.state["pr_labels"] = ["review-changes"]
        result = self.run_tri("review", "12", "--verdict", "approve", "--sha", "abcdef1",
                              "--body-file", "-", stdin="Looks good.\n")
        self.assertEqual(result.returncode, 1)
        self.assertIn(self.HEAD, result.stderr)
        self.assertIn(moved, result.stderr)
        self.assertIn("Review the new commits", result.stderr)
        self.assertTrue(self.posted_review())
        self.assertEqual(self.added_labels(), [])
        self.assertEqual(self.state_after()["pr_labels"], [])

    def test_approve_removes_label_when_head_moves_after_label(self) -> None:
        moved = "bbbbbbbbbbbbbbbb"
        self.state["pr_view_heads"] = [self.HEAD, self.HEAD, moved]
        result = self.run_tri("review", "12", "--verdict", "approve", "--sha", self.HEAD,
                              "--body-file", "-", stdin="Looks good.\n")
        self.assertEqual(result.returncode, 1)
        self.assertIn(self.HEAD, result.stderr)
        self.assertIn(moved, result.stderr)
        self.assertIn("Review the new commits", result.stderr)
        self.assertTrue(self.posted_review())
        self.assertEqual(self.added_labels(), ["review-approved"])
        self.assertNotIn("review-approved", self.state_after().get("pr_labels", []))
        self.assertNotIn("review-changes", self.state_after().get("pr_labels", []))

    def test_approve_keeps_label_when_head_returns_to_reviewed_sha(self) -> None:
        self.state["pr_view_heads"] = [self.HEAD, self.HEAD, self.HEAD]
        result = self.run_tri("review", "12", "--verdict", "approve", "--sha", "abcdef1",
                              "--body-file", "-", stdin="Looks good.\n")
        self.assertOk(result)
        self.assertEqual(self.added_labels(), ["review-approved"])

    def test_approve_removes_label_when_head_cannot_be_read_after_label(self) -> None:
        self.state["pr_view_fail_on"] = 3
        result = self.run_tri("review", "12", "--verdict", "approve", "--sha", self.HEAD,
                              "--body-file", "-", stdin="Looks good.\n")
        self.assertEqual(result.returncode, 1)
        self.assertIn("could not read the head", result.stderr)
        self.assertTrue(self.posted_review())
        self.assertNotIn("review-approved", self.state_after().get("pr_labels", []))

    def test_approve_does_not_label_when_head_cannot_be_read_before_label(self) -> None:
        self.state["pr_view_fail_on"] = 2
        result = self.run_tri("review", "12", "--verdict", "approve", "--sha", self.HEAD,
                              "--body-file", "-", stdin="Looks good.\n")
        self.assertEqual(result.returncode, 1)
        self.assertIn("could not read the head", result.stderr)
        self.assertTrue(self.posted_review())
        self.assertEqual(self.added_labels(), [])

    def test_approve_reports_when_stale_label_cannot_be_removed(self) -> None:
        moved = "bbbbbbbbbbbbbbbb"
        self.state["pr_view_heads"] = [self.HEAD, self.HEAD, moved]
        self.state["pr_edit_remove_fail"] = True
        result = self.run_tri("review", "12", "--verdict", "approve", "--sha", self.HEAD,
                              "--body-file", "-", stdin="Looks good.\n")
        self.assertEqual(result.returncode, 1)
        self.assertIn("review-approved may be on an unreviewed head", result.stderr)
        self.assertIn("removed by hand", result.stderr)
        self.assertTrue(self.posted_review())

    def fail_label_edit_after_add(self, error: str = "could not remove review-changes") -> None:
        self.state["pr_labels"] = ["review-changes"]
        self.state["pr_edit_fail_after_add"] = True
        self.state["pr_edit_error"] = error

    def test_approve_cleans_up_when_label_edit_fails_after_add_and_head_moved(self) -> None:
        moved = "bbbbbbbbbbbbbbbb"
        self.state["pr_view_heads"] = [self.HEAD, self.HEAD, moved]
        self.fail_label_edit_after_add()
        result = self.run_tri("review", "12", "--verdict", "approve", "--sha", self.HEAD,
                              "--body-file", "-", stdin="Looks good.\n")
        self.assertEqual(result.returncode, 1)
        self.assertIn(self.HEAD, result.stderr)
        self.assertIn(moved, result.stderr)
        self.assertIn("Review the new commits", result.stderr)
        self.assertIn("could not remove review-changes", result.stderr)
        self.assertTrue(self.posted_review())
        self.assertEqual(self.added_labels(), ["review-approved"])
        self.assertNotIn("review-approved", self.state_after().get("pr_labels", []))
        self.assertNotIn("review-changes", self.state_after().get("pr_labels", []))

    def test_approve_cleans_up_when_label_edit_fails_after_add_and_head_unreadable(self) -> None:
        self.state["pr_view_fail_on"] = 3
        self.fail_label_edit_after_add("label edit exploded")
        result = self.run_tri("review", "12", "--verdict", "approve", "--sha", self.HEAD,
                              "--body-file", "-", stdin="Looks good.\n")
        self.assertEqual(result.returncode, 1)
        self.assertIn("could not read the head", result.stderr)
        self.assertIn("label edit exploded", result.stderr)
        self.assertTrue(self.posted_review())
        self.assertEqual(self.added_labels(), ["review-approved"])
        self.assertNotIn("review-approved", self.state_after().get("pr_labels", []))
        self.assertNotIn("review-changes", self.state_after().get("pr_labels", []))

    def test_approve_leaves_labels_when_label_edit_fails_after_add_and_head_unchanged(self) -> None:
        self.fail_label_edit_after_add()
        result = self.run_tri("review", "12", "--verdict", "approve", "--sha", self.HEAD,
                              "--body-file", "-", stdin="Looks good.\n")
        self.assertEqual(result.returncode, 1)
        self.assertIn("could not remove review-changes", result.stderr)
        self.assertNotIn("Review the new commits", result.stderr)
        self.assertTrue(self.posted_review())
        self.assertEqual(self.added_labels(), ["review-approved"])
        self.assertEqual(self.state_after().get("pr_labels", []), ["review-changes", "review-approved"])
        removes = [c["args"] for c in self.calls()
                   if c["args"][:2] == ["pr", "edit"] and "--add-label" not in c["args"]]
        self.assertEqual(removes, [])

    def test_approve_includes_edit_error_when_cleanup_after_partial_label_fails(self) -> None:
        moved = "bbbbbbbbbbbbbbbb"
        self.state["pr_view_heads"] = [self.HEAD, self.HEAD, moved]
        self.fail_label_edit_after_add()
        self.state["pr_edit_remove_fail"] = True
        result = self.run_tri("review", "12", "--verdict", "approve", "--sha", self.HEAD,
                              "--body-file", "-", stdin="Looks good.\n")
        self.assertEqual(result.returncode, 1)
        self.assertIn(self.HEAD, result.stderr)
        self.assertIn(moved, result.stderr)
        self.assertIn("could not remove review-changes", result.stderr)
        self.assertIn("review-approved may be on an unreviewed head", result.stderr)
        self.assertIn("removed by hand", result.stderr)
        self.assertTrue(self.posted_review())
        self.assertIn("review-approved", self.state_after().get("pr_labels", []))

    def test_changes_does_not_recheck_when_head_moves(self) -> None:
        moved = "bbbbbbbbbbbbbbbb"
        self.state["pr_view_heads"] = [self.HEAD, moved, moved]
        result = self.run_tri("review", "12", "--verdict", "changes", "--sha", self.HEAD,
                              "--body-file", "-", stdin="Fix it.")
        self.assertOk(result)
        views = [c for c in self.calls() if c["args"][:2] == ["pr", "view"]]
        self.assertEqual(len(views), 1)
        self.assertEqual(self.added_labels(), ["review-changes"])

    def state_after(self) -> dict:
        return json.loads((self.tmp / "state.json").read_text())


class SetupBoard(TriforceTestCase):
    def test_creates_board_with_statuses(self) -> None:
        self.state["fields"] = [{**STATUS_FIELD, "options": [{"id": "x", "name": "Todo"}]}]
        result = self.run_tri("setup-board")
        self.assertOk(result)
        self.assertIn("Created board 'Triforce' (#9)", result.stdout)
        [gql] = [c for c in self.calls() if c["args"][:2] == ["api", "graphql"] and "mutation" in c["stdin"]]
        names = [o["name"] for o in json.loads(gql["stdin"])["variables"]["options"]]
        self.assertEqual(names, ["Ready", "In Progress", "In Review", "Done"])
        config = json.loads((self.repo / "triforce.json").read_text())
        self.assertEqual(config["board"], {"owner": "owner", "number": 9, "title": "Triforce"})
        self.assertTrue(any(c["args"][:2] == ["project", "link"] for c in self.calls()))
        created = [c["args"] for c in self.calls() if c["args"][:2] == ["label", "create"]]
        self.assertEqual([args[2] for args in created], ["review-approved", "review-changes", "gate"])
        self.assertNotIn("--force", created[-1])
        [listing] = [c["args"] for c in self.calls() if c["args"][:2] == ["label", "list"]]
        self.assertIn("--limit", listing)
        self.assertEqual(listing[listing.index("--limit") + 1], "10000")

    def test_reuses_existing_board_without_rewriting_options(self) -> None:
        self.state["projects"] = [{"number": 4, "title": "Triforce"}]
        self.state["fields"] = [{**STATUS_FIELD, "options": OPTIONS[:3]}]
        result = self.run_tri("setup-board")
        self.assertOk(result)
        self.assertIn("Using board", result.stdout)
        self.assertIn("needs Status options Done", result.stderr)
        self.assertFalse([c for c in self.calls() if c["args"][:2] == ["api", "graphql"] and "mutation" in c["stdin"]])
        self.assertEqual(json.loads((self.repo / "triforce.json").read_text())["board"]["number"], 4)

    def test_item_closed_workflow_off_warns(self) -> None:
        self.state["projects"] = [{"number": 4, "title": "Triforce"}]
        self.state["workflows"] = [{"name": "Item closed", "enabled": False}]
        result = self.run_tri("setup-board")
        self.assertOk(result)
        self.assertIn('"Item closed" workflow', result.stderr)
        self.assertIn("https://github.com/users/owner/projects/4/workflows", result.stderr)

    def test_item_closed_workflow_on_is_quiet(self) -> None:
        self.state["projects"] = [{"number": 4, "title": "Triforce"}]
        result = self.run_tri("setup-board")
        self.assertOk(result)
        self.assertNotIn("Item closed", result.stderr)

    def test_missing_project_scope_hint(self) -> None:
        self.state["no_project_scope"] = True
        result = self.run_tri("setup-board")
        self.assertEqual(result.returncode, 1)
        self.assertIn("gh auth refresh -s project", result.stderr)

    def test_existing_gate_label_is_left_alone(self) -> None:
        self.state["projects"] = [{"number": 4, "title": "Triforce"}]
        self.state["labels"] = [{"name": "Gate", "color": "ffffff", "description": "custom"}]
        result = self.run_tri("setup-board")
        self.assertOk(result)
        created = [c["args"] for c in self.calls() if c["args"][:2] == ["label", "create"]]
        self.assertEqual([args[2] for args in created], ["review-approved", "review-changes"])
        self.assertFalse(any(args[2].lower() == "gate" for args in created))
        [listing] = [c["args"] for c in self.calls() if c["args"][:2] == ["label", "list"]]
        self.assertIn("--limit", listing)

    def test_setup_board_concurrent_gate_create_succeeds(self) -> None:
        self.state["projects"] = [{"number": 4, "title": "Triforce"}]
        self.state["label_create_race"] = "GATE"
        result = self.run_tri("setup-board")
        self.assertOk(result)
        listings = [c["args"] for c in self.calls() if c["args"][:2] == ["label", "list"]]
        self.assertGreaterEqual(len(listings), 2)
        created = [c["args"][2] for c in self.calls() if c["args"][:2] == ["label", "create"]]
        self.assertIn("gate", created)


if __name__ == "__main__":
    unittest.main()

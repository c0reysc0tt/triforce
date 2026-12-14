"""Tests for scripts/check-spec-gate.py, run the way the hooks run it."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "check-spec-gate.py"
SPEC_FILES = ("requirements.md", "design.md", "tasks.md")


def git(cwd: Path, *args: str) -> str:
    result = subprocess.run(
        [
            "git",
            "-c", "user.name=test",
            "-c", "user.email=test@example.com",
            "-c", "commit.gpgsign=false",
            "-c", "init.defaultBranch=main",
            *args,
        ],
        cwd=cwd,
        check=True,
        capture_output=True,
        text=True,
    )
    return result.stdout.strip()


class GateTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.repo = self.make_repo("repo", gated=True)

    def make_repo(self, name: str, gated: bool) -> Path:
        repo = self.tmp / name
        repo.mkdir()
        git(repo, "init", "-q")
        if gated:
            (repo / "scripts").mkdir()
            shutil.copy(SCRIPT, repo / "scripts" / "check-spec-gate.py")
        (repo / "README.md").write_text("x\n")
        git(repo, "add", "-A")
        git(repo, "commit", "-q", "-m", "init")
        return repo

    def write_spec(self, root: Path, slug: str, skip: str = "", blank: str = "") -> None:
        spec = root / "specs" / slug
        spec.mkdir(parents=True, exist_ok=True)
        for name in SPEC_FILES:
            if name == skip:
                continue
            (spec / name).write_text("  \n" if name == blank else f"# {name}\n")

    def run_hook(self, tool_input: object, cwd: Path | None = None, raw: str | None = None,
                 repo: Path | None = None) -> subprocess.CompletedProcess:
        repo = repo or self.repo
        if raw is None:
            payload: dict = {"tool_name": "Edit", "tool_input": tool_input}
            if cwd is not None:
                payload["cwd"] = str(cwd)
            raw = json.dumps(payload)
        return subprocess.run(
            [sys.executable, str(repo / "scripts" / "check-spec-gate.py")],
            input=raw,
            capture_output=True,
            text=True,
            cwd=repo,
        )

    def run_paths(self, *paths: str, cwd: Path | None = None) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, str(self.repo / "scripts" / "check-spec-gate.py"), "--path", *paths],
            capture_output=True,
            text=True,
            cwd=cwd or self.repo,
        )

    def edit(self, path: Path | str, **kwargs) -> subprocess.CompletedProcess:
        return self.run_hook({"file_path": str(path)}, **kwargs)

    def assertAllowed(self, result: subprocess.CompletedProcess) -> None:
        self.assertEqual(result.returncode, 0, result.stderr)

    def assertBlocked(self, result: subprocess.CompletedProcess, *fragments: str) -> None:
        self.assertEqual(result.returncode, 2, f"expected block, stderr={result.stderr!r}")
        for fragment in fragments:
            self.assertIn(fragment, result.stderr)


class PlanningPaths(GateTestCase):
    def test_specs_allowed_on_main(self) -> None:
        self.assertAllowed(self.edit(self.repo / "specs" / "new" / "requirements.md"))

    def test_docs_allowed_on_main(self) -> None:
        self.assertAllowed(self.edit(self.repo / "docs" / "notes.md"))


class BranchRule(GateTestCase):
    def test_code_blocked_on_main(self) -> None:
        self.assertBlocked(self.edit(self.repo / "src" / "app.py"), "main")

    def test_code_blocked_on_non_matching_branch(self) -> None:
        git(self.repo, "switch", "-q", "-c", "feature/foo")
        self.write_spec(self.repo, "foo")
        self.assertBlocked(self.edit(self.repo / "src" / "app.py"), "feature/foo")

    def test_code_blocked_on_detached_head(self) -> None:
        git(self.repo, "switch", "-q", "--detach")
        self.assertBlocked(self.edit(self.repo / "src" / "app.py"), "detached HEAD")

    def test_uppercase_slug_blocked(self) -> None:
        git(self.repo, "switch", "-q", "-c", "feat/3-Foo")
        self.write_spec(self.repo, "Foo")
        self.assertBlocked(self.edit(self.repo / "src" / "app.py"), "feat/3-Foo")


class SpecRule(GateTestCase):
    def setUp(self) -> None:
        super().setUp()
        git(self.repo, "switch", "-q", "-c", "feat/7-widget")

    def test_missing_spec_blocked(self) -> None:
        result = self.edit(self.repo / "src" / "app.py")
        self.assertBlocked(result, "specs/widget/requirements.md", "specs/widget/design.md",
                           "specs/widget/tasks.md")

    def test_partial_spec_names_missing_file(self) -> None:
        self.write_spec(self.repo, "widget", skip="design.md")
        result = self.edit(self.repo / "src" / "app.py")
        self.assertBlocked(result, "specs/widget/design.md")
        self.assertNotIn("requirements.md", result.stderr)

    def test_blank_spec_file_blocked(self) -> None:
        self.write_spec(self.repo, "widget", blank="tasks.md")
        self.assertBlocked(self.edit(self.repo / "src" / "app.py"), "specs/widget/tasks.md")

    def test_other_slug_spec_does_not_count(self) -> None:
        self.write_spec(self.repo, "other")
        self.assertBlocked(self.edit(self.repo / "src" / "app.py"), "specs/widget/")

    def test_complete_spec_allowed(self) -> None:
        self.write_spec(self.repo, "widget")
        self.assertAllowed(self.edit(self.repo / "src" / "app.py"))
        self.assertAllowed(self.edit(self.repo / "AGENTS.md"))

    def test_new_file_in_missing_directory_allowed(self) -> None:
        self.write_spec(self.repo, "widget")
        self.assertAllowed(self.edit(self.repo / "a" / "b" / "c" / "new.py"))

    def test_linked_worktree_judged_by_its_own_branch(self) -> None:
        git(self.repo, "switch", "-q", "main")
        worktree = self.tmp / "wt"
        git(self.repo, "worktree", "add", "-q", "-b", "feat/9-gizmo", str(worktree))
        target = worktree / "src" / "app.py"
        self.assertBlocked(self.edit(target), "specs/gizmo/")
        self.write_spec(worktree, "gizmo")
        self.assertAllowed(self.edit(target))
        # The main checkout is still on main and still gated.
        self.assertBlocked(self.edit(self.repo / "src" / "app.py"), "main")


class Scope(GateTestCase):
    def test_outside_any_repository_allowed(self) -> None:
        outside = self.tmp / "scratch"
        outside.mkdir()
        self.assertAllowed(self.edit(outside / "notes.txt"))

    def test_repository_without_gate_allowed(self) -> None:
        other = self.make_repo("other", gated=False)
        self.assertAllowed(self.edit(other / "src" / "app.py"))

    def test_symlink_judged_by_real_path(self) -> None:
        (self.repo / "specs").mkdir()
        (self.repo / "linked").symlink_to(self.repo / "specs")
        self.assertAllowed(self.edit(self.repo / "linked" / "x.md"))


class Inputs(GateTestCase):
    def test_relative_path_resolved_against_cwd(self) -> None:
        sub = self.repo / "specs"
        sub.mkdir()
        self.assertAllowed(self.edit("notes.md", cwd=sub))
        self.assertBlocked(self.edit("notes.md", cwd=self.repo), "main")

    def test_mixed_patch_blocked_if_any_target_blocked(self) -> None:
        patch = "*** Begin Patch\n*** Add File: specs/a.md\n+x\n*** Update File: src/app.py\n*** End Patch\n"
        self.assertBlocked(self.run_hook({"command": patch}, cwd=self.repo), "main")

    def test_patch_of_only_specs_allowed(self) -> None:
        patch = "*** Begin Patch\n*** Add File: specs/a.md\n+x\n*** End Patch\n"
        self.assertAllowed(self.run_hook({"patchText": patch}, cwd=self.repo))

    def test_empty_input_blocked(self) -> None:
        self.assertBlocked(self.run_hook(None, raw=""))

    def test_malformed_json_blocked(self) -> None:
        self.assertBlocked(self.run_hook(None, raw="{nope"))

    def test_no_target_blocked(self) -> None:
        self.assertBlocked(self.run_hook({"content": "x"}))

    def test_path_mode_matches_hook_mode(self) -> None:
        self.assertAllowed(self.run_paths("specs/a.md", "docs/b.md"))
        self.assertBlocked(self.run_paths("specs/a.md", "src/app.py"), "main")
        git(self.repo, "switch", "-q", "-c", "feat/4-thing")
        self.write_spec(self.repo, "thing")
        self.assertAllowed(self.run_paths("src/app.py"))

    def test_path_mode_with_no_paths_blocked(self) -> None:
        self.assertBlocked(self.run_paths())


if __name__ == "__main__":
    unittest.main()

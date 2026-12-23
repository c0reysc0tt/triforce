"""Pre-commit hook, check setup, init-project hooksPath, and upgrade shipping."""

from __future__ import annotations

import os
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from test_check_spec_gate import ROOT, git, git_env
from test_triforce import AGENTS, UPGRADE, TriforceTestCase, Upgrade, commit_all

HOOK = ROOT / ".githooks" / "pre-commit"
TRIFORCE = ROOT / "scripts" / "triforce"


def run_git_commit(cwd: Path, message: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["git", "-c", "user.name=test", "-c", "user.email=test@example.com",
         "-c", "commit.gpgsign=false", "commit", "-q", "-m", message],
        cwd=cwd, capture_output=True, text=True, env=git_env(),
    )


def run_tri(cwd: Path, *args: str, env: dict | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(TRIFORCE), *args],
        cwd=cwd, capture_output=True, text=True, env=git_env(env),
    )


class HookRepo(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.repo = self.tmp / "app"
        self.repo.mkdir()
        git(self.repo, "init", "-q")
        (self.repo / "scripts").mkdir()
        shutil.copy(TRIFORCE, self.repo / "scripts" / "triforce")
        shutil.copytree(ROOT / ".githooks", self.repo / ".githooks")
        (self.repo / "AGENTS.md").write_text(AGENTS.format(unit="`true`"))
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", "init")
        git(self.repo, "config", "core.hooksPath", ".githooks")

    def write_unit(self, command: str) -> None:
        (self.repo / "AGENTS.md").write_text(AGENTS.format(unit=command))


class PreCommit(HookRepo):
    def test_hook_is_executable_posix_sh(self) -> None:
        text = HOOK.read_text(encoding="utf-8")
        self.assertTrue(text.startswith("#!/bin/sh\n"))
        self.assertTrue(HOOK.stat().st_mode & stat.S_IXUSR)
        self.assertFalse((ROOT / ".githooks" / "pre-merge-commit").exists())
        mode = git(self.repo, "ls-files", "-s", ".githooks/pre-commit")
        self.assertTrue(mode.startswith("100755 "), mode)
        listing = git(ROOT, "ls-files", "-s", ".githooks/pre-commit")
        self.assertTrue(listing.startswith("100755 "), listing)

    def test_commit_fails_when_fast_checks_fail(self) -> None:
        self.write_unit("`false`")
        (self.repo / "change.txt").write_text("no\n")
        git(self.repo, "add", "change.txt")
        before = git(self.repo, "rev-parse", "HEAD")
        result = run_git_commit(self.repo, "should fail")
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(git(self.repo, "rev-parse", "HEAD"), before)
        self.assertIn("FAILED", result.stdout + result.stderr)

    def test_commit_succeeds_when_fast_checks_pass(self) -> None:
        (self.repo / "change.txt").write_text("yes\n")
        git(self.repo, "add", "change.txt")
        result = run_git_commit(self.repo, "should pass")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("lint-ran", result.stdout + result.stderr)

    def test_commit_succeeds_when_fast_commands_are_not_set(self) -> None:
        (self.repo / "AGENTS.md").write_text("""# Rules

## Project Commands
| Purpose | Command |
| --- | --- |
| Install / setup | _not set_ |
| Format check | _not set_ |
| Lint (fast) | _not set_ |
| Unit tests (fast) | _not set_ |
| Full test suite | _not set_ |
| Build / run | _not set_ |
""")
        (self.repo / "change.txt").write_text("skip\n")
        git(self.repo, "add", "change.txt")
        result = run_git_commit(self.repo, "not set")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("not set, skipped", result.stdout + result.stderr)

    def test_commit_from_subfolder_runs_from_repo_root(self) -> None:
        sub = self.repo / "src"
        sub.mkdir()
        (sub / "mod.py").write_text("x = 1\n")
        git(self.repo, "add", "src/mod.py")
        result = run_git_commit(sub, "from subfolder")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("lint-ran", result.stdout + result.stderr)

    def test_merge_does_not_run_pre_commit(self) -> None:
        git(self.repo, "checkout", "-q", "-b", "topic")
        (self.repo / "topic.txt").write_text("topic\n")
        git(self.repo, "add", "topic.txt")
        self.assertEqual(run_git_commit(self.repo, "topic").returncode, 0)
        git(self.repo, "checkout", "-q", "main")
        self.write_unit("`false`")
        git(self.repo, "add", "AGENTS.md")
        git(self.repo, "-c", "core.hooksPath=/dev/null", "commit", "-q", "-m", "failing checks")
        result = subprocess.run(
            ["git", "-c", "user.name=test", "-c", "user.email=test@example.com",
             "-c", "commit.gpgsign=false", "merge", "--no-edit", "topic"],
            cwd=self.repo, capture_output=True, text=True, env=git_env(),
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertTrue((self.repo / "topic.txt").exists())


class ProjectFromTemplate(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.repo = self.tmp / "my-app"
        self.repo.mkdir()
        git(self.repo, "init", "-q")
        (self.repo / "scripts").mkdir()
        for name in ("init-project", "triforce"):
            shutil.copy(ROOT / "scripts" / name, self.repo / "scripts" / name)
        shutil.copytree(ROOT / ".githooks", self.repo / ".githooks")
        shutil.copytree(ROOT / ".triforce", self.repo / ".triforce",
                        ignore=shutil.ignore_patterns("__pycache__"))
        shutil.copy(ROOT / "AGENTS.md", self.repo / "AGENTS.md")
        shutil.copy(ROOT / "README.md", self.repo / "README.md")
        shutil.copy(ROOT / "LICENSE", self.repo / "LICENSE")
        shutil.copy(ROOT / "triforce.json", self.repo / "triforce.json")
        workflow = self.repo / ".github" / "workflows"
        workflow.mkdir(parents=True)
        (workflow / "template-checks.yml").write_text("template checks\n")
        (workflow / "ci.yml").write_text("project ci\n")
        git(self.repo, "remote", "add", "origin", "git@github.com:someone/my-app.git")
        result = subprocess.run(
            ["bash", "scripts/init-project"], cwd=self.repo, capture_output=True, text=True,
            env=git_env({"TRIFORCE_GH": "false"}), stdin=subprocess.DEVNULL,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        git(self.repo, "add", "-A")
        committed = run_git_commit(self.repo, "initialise")
        self.assertEqual(committed.returncode, 0, committed.stdout + committed.stderr)

    def test_init_project_sets_hooks_path(self) -> None:
        self.assertEqual(git(self.repo, "config", "--local", "--get", "core.hooksPath"), ".githooks")

    def test_failing_fast_check_blocks_commit(self) -> None:
        (self.repo / "AGENTS.md").write_text(
            (self.repo / "AGENTS.md").read_text().replace(
                "| Unit tests (fast) | _not set_ |", "| Unit tests (fast) | `false` |"))
        (self.repo / "later.txt").write_text("x\n")
        git(self.repo, "add", "-A")
        result = run_git_commit(self.repo, "blocked")
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_unset_fast_commands_allow_commit(self) -> None:
        (self.repo / "ok.txt").write_text("ok\n")
        git(self.repo, "add", "ok.txt")
        result = run_git_commit(self.repo, "still unset")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("not set, skipped", result.stdout + result.stderr)


class CheckSetup(HookRepo):
    def setUp(self) -> None:
        super().setUp()
        git(self.repo, "config", "--unset", "core.hooksPath")

    def test_sets_hooks_path_when_unset(self) -> None:
        result = run_tri(self.repo, "check", "setup")
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        self.assertEqual(git(self.repo, "config", "--get", "core.hooksPath"), ".githooks")
        self.assertIn(".githooks", result.stdout)

    def test_already_githooks_prints_nothing_about_it(self) -> None:
        git(self.repo, "config", "core.hooksPath", ".githooks")
        result = run_tri(self.repo, "check", "setup")
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        combined = result.stdout + result.stderr
        self.assertNotIn("hooksPath", combined)
        self.assertNotIn("githooks", combined)
        self.assertEqual(git(self.repo, "config", "--get", "core.hooksPath"), ".githooks")

    def test_other_repository_value_is_left_with_warning(self) -> None:
        git(self.repo, "config", "core.hooksPath", "other-hooks")
        result = run_tri(self.repo, "check", "setup")
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        self.assertEqual(git(self.repo, "config", "--get", "core.hooksPath"), "other-hooks")
        warning = result.stderr + result.stdout
        self.assertIn("other-hooks", warning)
        self.assertIn(".githooks", warning)
        origin = git(self.repo, "config", "--show-origin", "--get", "core.hooksPath")
        self.assertIn(origin.split("\t", 1)[0], warning)

    def test_global_hooks_path_is_left_with_warning(self) -> None:
        global_config = self.tmp / "global.gitconfig"
        global_config.write_text("[core]\n\thooksPath = /opt/owner-hooks\n")
        result = run_tri(self.repo, "check", "setup", env={"GIT_CONFIG_GLOBAL": str(global_config)})
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        local = subprocess.run(
            ["git", "config", "--local", "--get", "core.hooksPath"],
            cwd=self.repo, capture_output=True, text=True, env=git_env({"GIT_CONFIG_GLOBAL": str(global_config)}),
        )
        self.assertNotEqual(local.returncode, 0)
        warning = result.stderr + result.stdout
        self.assertIn("/opt/owner-hooks", warning)
        self.assertIn(".githooks", warning)
        self.assertIn(str(global_config), warning)

    def test_system_hooks_path_is_left_with_warning(self) -> None:
        system_config = self.tmp / "system.gitconfig"
        system_config.write_text("[core]\n\thooksPath = /opt/system-hooks\n")
        empty_global = self.tmp / "empty-global"
        empty_global.write_text("")
        result = run_tri(
            self.repo, "check", "setup",
            env={"GIT_CONFIG_GLOBAL": str(empty_global),
                 "GIT_CONFIG_SYSTEM": str(system_config)},
        )
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        local = subprocess.run(
            ["git", "config", "--local", "--get", "core.hooksPath"],
            cwd=self.repo, capture_output=True, text=True,
            env=git_env({"GIT_CONFIG_GLOBAL": str(empty_global),
                         "GIT_CONFIG_SYSTEM": str(system_config)}),
        )
        self.assertNotEqual(local.returncode, 0)
        warning = result.stderr + result.stdout
        self.assertIn("/opt/system-hooks", warning)
        self.assertIn(".githooks", warning)
        self.assertIn(str(system_config), warning)

    def test_outside_git_work_tree_skips_hook_step(self) -> None:
        tarball = self.tmp / "tarball"
        tarball.mkdir()
        shutil.copy(self.repo / "AGENTS.md", tarball / "AGENTS.md")
        result = run_tri(tarball, "check", "setup")
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        self.assertIn("Not a Git work tree", result.stdout)
        self.assertIn("setup checks passed", result.stdout)


class WorktreeHook(TriforceTestCase):
    def setUp(self) -> None:
        super().setUp()
        (self.repo / "scripts").mkdir()
        shutil.copy(TRIFORCE, self.repo / "scripts" / "triforce")
        shutil.copytree(ROOT / ".githooks", self.repo / ".githooks")
        commit_all(self.repo, "hook")
        git(self.repo, "push", "-q")
        git(self.repo, "config", "core.hooksPath", ".githooks")

    def test_start_worktree_uses_its_own_hook(self) -> None:
        self.assertOk(self.run_tri("start", "7"))
        path = self.tmp / "app.worktrees" / "feat" / "7-widget"
        hook = path / ".githooks" / "pre-commit"
        hook.write_text("#!/bin/sh\necho worktree-hook-ran\n")
        hook.chmod(0o755)
        (path / "work.txt").write_text("from worktree\n")
        git(path, "add", "work.txt", ".githooks/pre-commit")
        result = run_git_commit(path, "worktree commit")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("worktree-hook-ran", result.stdout + result.stderr)

    def test_failing_checks_block_worktree_commit(self) -> None:
        self.assertOk(self.run_tri("start", "7"))
        path = self.tmp / "app.worktrees" / "feat" / "7-widget"
        (path / "AGENTS.md").write_text(AGENTS.format(unit="`false`"))
        (path / "work.txt").write_text("blocked\n")
        git(path, "add", "work.txt", "AGENTS.md")
        before = git(path, "rev-parse", "HEAD")
        result = run_git_commit(path, "blocked worktree")
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(git(path, "rev-parse", "HEAD"), before)


class UpgradeHook(Upgrade):
    def add_template_hook(self, body: str = "#!/bin/sh\n# template hook\n") -> None:
        hook = self.template / ".githooks" / "pre-commit"
        hook.parent.mkdir(parents=True, exist_ok=True)
        hook.write_text(body)
        hook.chmod(0o755)
        commit_all(self.template, "template hook")
        self.sha = git(self.template, "rev-parse", "--short", "HEAD")

    def test_upgrade_copies_githooks_and_notes_setup(self) -> None:
        self.add_template_hook()
        result = self.run_tri("upgrade")
        self.assertOk(result)
        listing = git(self.repo, "ls-tree", "-r", f"origin/{UPGRADE}", ".githooks/pre-commit")
        self.assertIn("100755", listing)
        self.assertEqual(self.branch_file(".githooks/pre-commit"), "#!/bin/sh\n# template hook")
        [create] = [c["args"] for c in self.calls() if c["args"][:2] == ["pr", "create"]]
        body = create[create.index("--body") + 1]
        self.assertIn("scripts/triforce check setup", body)
        self.assertIn(".githooks/pre-commit", body)

    def test_upgrade_replaces_project_hook_and_lists_it(self) -> None:
        project_hook = self.repo / ".githooks" / "pre-commit"
        project_hook.parent.mkdir(parents=True)
        project_hook.write_text("#!/bin/sh\n# project hook\n")
        project_hook.chmod(0o755)
        commit_all(self.repo, "project hook")
        git(self.repo, "push", "-q")
        self.add_template_hook("#!/bin/sh\n# template hook v2\n")
        result = self.run_tri("upgrade")
        self.assertOk(result)
        self.assertEqual(self.branch_file(".githooks/pre-commit"), "#!/bin/sh\n# template hook v2")
        [create] = [c["args"] for c in self.calls() if c["args"][:2] == ["pr", "create"]]
        body = create[create.index("--body") + 1]
        self.assertIn(".githooks/pre-commit", body)

    def upgrade_worktree(self) -> Path:
        path = self.tmp / "app.worktrees" / "triforce" / "upgrade"
        path.parent.mkdir(parents=True, exist_ok=True)
        git(self.repo, "worktree", "add", "--quiet", "--no-track", "-b", UPGRADE, str(path), "main")
        return path

    def test_upgrade_stops_when_hook_path_is_a_folder(self) -> None:
        hook_dir = self.repo / ".githooks" / "pre-commit"
        hook_dir.mkdir(parents=True)
        (hook_dir / "keep.txt").write_text("tracked\n")
        commit_all(self.repo, "hook folder")
        git(self.repo, "push", "-q")
        self.add_template_hook()
        path = self.upgrade_worktree()
        (self.repo / ".git" / "info" / "exclude").write_text(".githooks/pre-commit/pre-commit\n")
        ignored = path / ".githooks" / "pre-commit" / "pre-commit"
        ignored.write_text("OWNER SECRET\n")
        result = self.run_tri("upgrade")
        self.assertEqual(result.returncode, 1)
        self.assertTrue("ignored files" in result.stderr or "that path is a folder" in result.stderr,
                        result.stderr)
        self.assertEqual(ignored.read_text(), "OWNER SECRET\n")
        self.assertEqual((path / ".githooks" / "pre-commit" / "keep.txt").read_text(), "tracked\n")

    def test_upgrade_stops_when_hook_path_is_a_folder_without_ignored_files(self) -> None:
        hook_dir = self.repo / ".githooks" / "pre-commit"
        hook_dir.mkdir(parents=True)
        (hook_dir / "keep.txt").write_text("tracked\n")
        commit_all(self.repo, "hook folder")
        git(self.repo, "push", "-q")
        self.add_template_hook()
        result = self.run_tri("upgrade")
        self.assertEqual(result.returncode, 1)
        self.assertIn("that path is a folder", result.stderr)
        path = self.tmp / "app.worktrees" / "triforce" / "upgrade"
        self.assertEqual((path / ".githooks" / "pre-commit" / "keep.txt").read_text(), "tracked\n")

    def test_upgrade_commits_hook_when_githooks_are_ignored(self) -> None:
        (self.repo / ".gitignore").write_text(".githooks/\n")
        commit_all(self.repo, "ignore hooks")
        git(self.repo, "push", "-q")
        self.add_template_hook()
        result = self.run_tri("upgrade")
        self.assertOk(result)
        listing = git(self.repo, "ls-tree", "-r", f"origin/{UPGRADE}", ".githooks/pre-commit")
        self.assertIn("100755", listing)
        self.assertEqual(self.branch_file(".githooks/pre-commit"), "#!/bin/sh\n# template hook")
        [create] = [c["args"] for c in self.calls() if c["args"][:2] == ["pr", "create"]]
        body = create[create.index("--body") + 1]
        self.assertIn(".githooks/pre-commit", body)

    def test_upgrade_commits_hook_when_exclude_ignores_it(self) -> None:
        (self.repo / ".gitignore").write_text(".githooks/\n")
        commit_all(self.repo, "ignore hooks")
        git(self.repo, "push", "-q")
        self.add_template_hook()
        path = self.upgrade_worktree()
        (self.repo / ".git" / "info" / "exclude").write_text(".githooks/pre-commit\n")
        (path / ".githooks").mkdir()
        (path / ".githooks" / "notes").write_text("owner notes\n")
        result = self.run_tri("upgrade")
        self.assertOk(result)
        listing = git(self.repo, "ls-tree", "-r", f"origin/{UPGRADE}", ".githooks/pre-commit")
        self.assertIn("100755", listing)
        self.assertEqual((path / ".githooks" / "notes").read_text(), "owner notes\n")
        self.assertNotIn(".githooks/notes", git(self.repo, "ls-tree", "-r", "--name-only", f"origin/{UPGRADE}"))

    def test_upgrade_keeps_ignored_hook_already_on_disk(self) -> None:
        (self.repo / ".gitignore").write_text(".githooks/\n")
        commit_all(self.repo, "ignore hooks")
        git(self.repo, "push", "-q")
        self.add_template_hook()
        path = self.upgrade_worktree()
        hook = path / ".githooks" / "pre-commit"
        hook.parent.mkdir()
        hook.write_text("OWNER HOOK\n")
        result = self.run_tri("upgrade")
        self.assertEqual(result.returncode, 1)
        self.assertIn("ignored files", result.stderr)
        self.assertEqual(hook.read_text(), "OWNER HOOK\n")

    def test_upgrade_stops_when_githooks_is_a_symlink(self) -> None:
        self.add_template_hook()
        path = self.upgrade_worktree()
        owner = self.tmp / "owner-hooks"
        owner.mkdir()
        hook = owner / "pre-commit"
        hook.write_text("OWNER HOOK\n")
        os.symlink(owner, path / ".githooks")
        (self.repo / ".git" / "info" / "exclude").write_text(".githooks\n")
        result = self.run_tri("upgrade")
        self.assertEqual(result.returncode, 1)
        self.assertIn("symlink", result.stderr)
        self.assertEqual(hook.read_text(), "OWNER HOOK\n")
        self.assertEqual(self.pr_creates(), [])

    def test_upgrade_stops_when_ignored_hook_uses_a_case_alias(self) -> None:
        probe = self.tmp / "CaseProbe"
        probe.write_text("x")
        insensitive = (self.tmp / "caseprobe").exists()
        probe.unlink()
        if not insensitive:
            self.skipTest("case-insensitive filesystem required")
        self.add_template_hook()
        path = self.upgrade_worktree()
        hook = path / ".GITHOOKS" / "pre-commit"
        hook.parent.mkdir()
        hook.write_text("OWNER HOOK\n")
        (self.repo / ".git" / "info" / "exclude").write_text(".GITHOOKS/\n")
        result = self.run_tri("upgrade")
        self.assertEqual(result.returncode, 1)
        self.assertIn("ignored files", result.stderr)
        self.assertEqual(hook.read_text(), "OWNER HOOK\n")
        self.assertEqual(self.pr_creates(), [])

    def test_upgrade_commit_skips_failing_project_hook(self) -> None:
        shutil.copy(TRIFORCE, self.template / "scripts" / "triforce")
        self.add_template_hook(HOOK.read_text(encoding="utf-8"))
        (self.repo / "scripts").mkdir(exist_ok=True)
        shutil.copy(TRIFORCE, self.repo / "scripts" / "triforce")
        shutil.copytree(ROOT / ".githooks", self.repo / ".githooks")
        (self.repo / "AGENTS.md").write_text(
            (self.repo / "AGENTS.md").read_text().replace(
                "| Unit tests (fast) | `true` |", "| Unit tests (fast) | `false` |"))
        commit_all(self.repo, "failing checks")
        git(self.repo, "push", "-q")
        git(self.repo, "config", "core.hooksPath", ".githooks")
        (self.repo / "blocked.txt").write_text("no\n")
        git(self.repo, "add", "blocked.txt")
        blocked = run_git_commit(self.repo, "must fail")
        self.assertNotEqual(blocked.returncode, 0)
        result = self.run_tri("upgrade")
        self.assertOk(result)
        [create] = [c["args"] for c in self.calls() if c["args"][:2] == ["pr", "create"]]
        body = create[create.index("--body") + 1]
        self.assertIn("CI checks the change", body)
        self.assertIn("skipped the pre-commit hook", body)


class WorkerDocs(unittest.TestCase):
    def test_worker_never_no_verify(self) -> None:
        text = (ROOT / ".agents" / "roles" / "worker.md").read_text(encoding="utf-8")
        self.assertIn("--no-verify", text)

    def test_docs_explain_hook_and_setup(self) -> None:
        text = (ROOT / "docs" / "triforce.md").read_text(encoding="utf-8")
        self.assertIn(".githooks/pre-commit", text)
        self.assertIn("check setup", text)
        self.assertIn("core.hooksPath", text)


if __name__ == "__main__":
    unittest.main()

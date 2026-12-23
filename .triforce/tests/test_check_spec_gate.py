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

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "check-spec-gate.py"
SPEC_FILES = ("requirements.md", "design.md", "tasks.md")
_EMPTY_GLOBAL_CONFIG: str | None = None


def empty_global_config() -> str:
    """An empty Git config file so fixture commits ignore the Owner's global hooks."""
    global _EMPTY_GLOBAL_CONFIG
    if _EMPTY_GLOBAL_CONFIG is None:
        handle, path = tempfile.mkstemp(prefix="triforce-gitconfig-")
        os.close(handle)
        _EMPTY_GLOBAL_CONFIG = path
    return _EMPTY_GLOBAL_CONFIG


def git_env(extra: dict | None = None) -> dict:
    env = {**os.environ, "GIT_CONFIG_GLOBAL": empty_global_config()}
    if extra:
        env.update(extra)
    return env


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
        env=git_env(),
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


TEMPLATE_SLUG = "owner/template-repo"


class TemplateMode(GateTestCase):
    def mark_template(self, repo: Path, slug: str = TEMPLATE_SLUG) -> None:
        marker = repo / ".triforce" / "TEMPLATE.md"
        marker.parent.mkdir(exist_ok=True)
        marker.write_text(f"---\ntemplate_repo: {slug}\n---\n\n# Template\n")

    def set_origin(self, url: str) -> None:
        git(self.repo, "remote", "add", "origin", url)

    def test_template_origin_allows_code_on_main(self) -> None:
        self.mark_template(self.repo)
        self.set_origin("placeholder")
        for url in (
            "git@github.com:owner/template-repo.git",
            "https://github.com/owner/template-repo",
            "https://github.com/Owner/Template-Repo.git",
            "ssh://git@github.com/owner/template-repo.git",
        ):
            with self.subTest(url=url):
                git(self.repo, "remote", "set-url", "origin", url)
                self.assertAllowed(self.edit(self.repo / "src" / "app.py"))

    def test_copy_with_other_origin_is_gated_with_hint(self) -> None:
        self.mark_template(self.repo)
        self.set_origin("git@github.com:owner/new-project.git")
        self.assertBlocked(self.edit(self.repo / "src" / "app.py"), "main", "scripts/init-project")

    def test_similar_repo_name_is_not_template(self) -> None:
        self.mark_template(self.repo)
        self.set_origin("git@github.com:owner/template-repo-copy.git")
        self.assertBlocked(self.edit(self.repo / "src" / "app.py"), "scripts/init-project")

    def test_copy_without_origin_is_gated(self) -> None:
        self.mark_template(self.repo)
        self.assertBlocked(self.edit(self.repo / "src" / "app.py"), "scripts/init-project")

    def test_marker_without_template_repo_is_gated(self) -> None:
        marker = self.repo / ".triforce" / "TEMPLATE.md"
        marker.parent.mkdir()
        marker.write_text("# no front matter\n")
        self.set_origin("git@github.com:owner/template-repo.git")
        self.assertBlocked(self.edit(self.repo / "src" / "app.py"), "scripts/init-project")

    def test_initialised_project_has_no_hint(self) -> None:
        self.set_origin("git@github.com:owner/new-project.git")
        result = self.edit(self.repo / "src" / "app.py")
        self.assertBlocked(result, "main")
        self.assertNotIn("init-project", result.stderr)


class InitProject(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.repo = self.tmp / "my-app"
        self.repo.mkdir()
        git(self.repo, "init", "-q")
        (self.repo / "scripts").mkdir()
        for name in ("init-project", "triforce"):
            shutil.copy(ROOT / "scripts" / name, self.repo / "scripts" / name)
        shutil.copytree(ROOT / ".triforce", self.repo / ".triforce",
                        ignore=shutil.ignore_patterns("__pycache__"))
        (self.repo / "README.md").write_text("# Triforce template\n")
        (self.repo / "LICENSE").write_text("MIT License\n")
        docs = self.repo / "docs"
        docs.mkdir()
        shutil.copy(ROOT / "docs" / "review-lessons.md", docs / "review-lessons.md")
        workflow = self.repo / ".github" / "workflows"
        workflow.mkdir(parents=True)
        (workflow / "template-checks.yml").write_text("template checks\n")
        (workflow / "ci.yml").write_text("project ci\n")

    def run_init(self, *args: str) -> subprocess.CompletedProcess:
        env = git_env({"TRIFORCE_GH": "false"})
        return subprocess.run(["bash", "scripts/init-project", *args], cwd=self.repo,
                              capture_output=True, text=True, env=env, stdin=subprocess.DEVNULL)

    def template_repo(self) -> str:
        text = (ROOT / ".triforce" / "TEMPLATE.md").read_text()
        return text.split("template_repo:", 1)[1].split()[0]

    def test_refuses_in_template(self) -> None:
        git(self.repo, "remote", "add", "origin", f"git@github.com:{self.template_repo()}.git")
        result = self.run_init()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("template", result.stderr)
        self.assertTrue((self.repo / ".triforce" / "TEMPLATE.md").exists())

    def test_initialises_copy(self) -> None:
        git(self.repo, "remote", "add", "origin", "git@github.com:someone/my-app.git")
        result = self.run_init()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse((self.repo / ".triforce").exists())
        self.assertFalse((self.repo / ".github" / "workflows" / "template-checks.yml").exists())
        self.assertTrue((self.repo / ".github" / "workflows" / "ci.yml").exists())
        self.assertFalse((self.repo / "LICENSE").exists())
        self.assertIn("LICENSE", result.stdout)
        readme = (self.repo / "README.md").read_text()
        self.assertTrue(readme.startswith("# my-app\n"))
        self.assertIn("docs/triforce.md", readme)
        self.assertEqual(
            (self.repo / "docs" / "review-lessons.md").read_text(),
            (ROOT / "docs" / "review-lessons.md").read_text(),
        )
        self.assertIn("Project Commands", result.stdout)
        self.assertIn("Board not set up", result.stdout)
        config = json.loads((self.repo / "triforce.json").read_text())
        self.assertEqual(config["template"], self.template_repo())
        self.assertEqual(git(self.repo, "config", "--local", "--get", "core.hooksPath"), ".githooks")

    def test_name_argument(self) -> None:
        self.assertEqual(self.run_init("Shiny App").returncode, 0)
        self.assertTrue((self.repo / "README.md").read_text().startswith("# Shiny App\n"))

    def test_second_run_reports_done(self) -> None:
        self.assertEqual(self.run_init().returncode, 0)
        result = self.run_init()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("already", result.stderr)


if __name__ == "__main__":
    unittest.main()

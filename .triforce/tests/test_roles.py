"""Role files, wrappers, session-start reminders, and the Choosing a role rules."""

from __future__ import annotations

import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ROLE_DIR = ROOT / ".agents" / "roles"
WRAPPERS = {
    ROOT / ".claude" / "agents" / "tpo.md": ROLE_DIR / "planner.md",
    ROOT / ".opencode" / "agents" / "worker.md": ROLE_DIR / "worker.md",
    ROOT / ".codex" / "agents" / "reviewer.toml": ROLE_DIR / "reviewer.md",
}
REMINDER = "Choose your role as described in Choosing a role in AGENTS.md before doing anything else."
ROLE_FILES = ("planner.md", "worker.md", "reviewer.md")


def frontmatter(text: str) -> dict[str, str]:
    if not text.startswith("---\n"):
        raise AssertionError("missing frontmatter")
    end = text.find("\n---\n", 4)
    if end < 0:
        raise AssertionError("unclosed frontmatter")
    fields = {}
    for line in text[4:end].splitlines():
        if ":" not in line:
            continue
        key, value = line.split(":", 1)
        fields[key.strip()] = value.strip()
    return fields


def session_start_commands(path: Path) -> list[str]:
    data = json.loads(path.read_text(encoding="utf-8"))
    commands = []
    for group in data.get("hooks", {}).get("SessionStart", []):
        for hook in group.get("hooks", []):
            if hook.get("type") == "command":
                commands.append(hook.get("command", ""))
    return commands


def pre_tool_use_commands(path: Path) -> list[str]:
    data = json.loads(path.read_text(encoding="utf-8"))
    commands = []
    for group in data.get("hooks", {}).get("PreToolUse", []):
        for hook in group.get("hooks", []):
            if hook.get("type") == "command":
                commands.append(hook.get("command", ""))
    return commands


class Roles(unittest.TestCase):
    def test_role_files_exist(self) -> None:
        for name in ROLE_FILES:
            self.assertTrue((ROLE_DIR / name).is_file(), name)

    def test_wrappers_name_existing_role_files(self) -> None:
        for wrapper, role in WRAPPERS.items():
            text = wrapper.read_text(encoding="utf-8")
            relative = str(role.relative_to(ROOT))
            self.assertIn(relative, text, wrapper.name)
            self.assertTrue(role.is_file(), relative)

    def test_claude_wrapper_keeps_frontmatter(self) -> None:
        fields = frontmatter((ROOT / ".claude" / "agents" / "tpo.md").read_text(encoding="utf-8"))
        self.assertEqual(fields.get("name"), "tpo")
        self.assertTrue(fields.get("description"))

    def test_opencode_wrapper_keeps_frontmatter(self) -> None:
        fields = frontmatter((ROOT / ".opencode" / "agents" / "worker.md").read_text(encoding="utf-8"))
        self.assertTrue(fields.get("description"))
        self.assertEqual(fields.get("mode"), "primary")

    def test_codex_wrapper_is_valid_toml(self) -> None:
        try:
            import tomllib
        except ImportError:
            self.skipTest("tomllib is not available")
        data = tomllib.loads((ROOT / ".codex" / "agents" / "reviewer.toml").read_text(encoding="utf-8"))
        self.assertEqual(data.get("name"), "reviewer")
        self.assertIn(".agents/roles/reviewer.md", data.get("developer_instructions", ""))

    def test_claude_session_start_keeps_spec_gate(self) -> None:
        path = ROOT / ".claude" / "settings.json"
        self.assertTrue(any(REMINDER in command for command in session_start_commands(path)))
        self.assertTrue(any("check-spec-gate.py" in command for command in pre_tool_use_commands(path)))

    def test_codex_session_start_keeps_spec_gate(self) -> None:
        path = ROOT / ".codex" / "hooks.json"
        self.assertTrue(any(REMINDER in command for command in session_start_commands(path)))
        self.assertTrue(any("check-spec-gate.py" in command for command in pre_tool_use_commands(path)))

    def load_triforce(self):
        import importlib.machinery
        import importlib.util
        loader = importlib.machinery.SourceFileLoader("triforce_script", str(ROOT / "scripts" / "triforce"))
        module = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
        loader.exec_module(module)
        return module

    def test_upgrade_ships_role_files(self) -> None:
        self.assertIn(".agents/roles/", self.load_triforce().UPGRADE_FILES)

    def test_upgrade_migrates_legacy_tool_bindings(self) -> None:
        tri = self.load_triforce()
        template = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
        legacy = template.replace(
            "| Role | Tool | Role file | Role profile | Spec gate hook |\n"
            "| --- | --- | --- | --- | --- |\n"
            "| Planner | Claude Code | `.agents/roles/planner.md` | `.claude/agents/tpo.md` | `.claude/settings.json` |\n"
            "| Worker | OpenCode | `.agents/roles/worker.md` | `.opencode/agents/worker.md` | `.opencode/plugins/spec-gate.js` |\n"
            "| Reviewer | Codex | `.agents/roles/reviewer.md` | `.codex/agents/reviewer.toml` | `.codex/hooks.json` |\n",
            "| Role | Tool | Role profile | Spec gate hook |\n"
            "| --- | --- | --- | --- |\n"
            "| Planner | Claude Code | `.claude/agents/tpo.md` | `.claude/settings.json` |\n"
            "| Worker | Cursor | `.custom/worker.md` | `.custom/gate.js` |\n"
            "| Reviewer | Codex | `.codex/agents/reviewer.toml` | `.codex/hooks.json` |\n",
        )
        merged = tri.merge_agents(template, legacy)
        self.assertIn("| Role | Tool | Role file | Role profile | Spec gate hook |", merged)
        self.assertIn("| Worker | Cursor | `.agents/roles/worker.md` | `.custom/worker.md` | `.custom/gate.js` |", merged)
        self.assertIn("| Planner | Claude Code | `.agents/roles/planner.md` | `.claude/agents/tpo.md` | `.claude/settings.json` |", merged)
        self.assertNotIn("| Role | Tool | Role profile | Spec gate hook |", merged)
        self.assertIn("This table lists the suggested tool for each role, the role file", merged)

    def test_upgrade_keeps_existing_role_file_column(self) -> None:
        tri = self.load_triforce()
        template = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
        project = template.replace("`.agents/roles/worker.md`", "`.agents/roles/custom-worker.md`")
        merged = tri.merge_agents(template, project)
        self.assertIn("`.agents/roles/custom-worker.md`", merged)
        self.assertNotIn("| Worker | OpenCode | `.agents/roles/worker.md` |", merged)

    def test_kept_table_same_header_is_unchanged(self) -> None:
        tri = self.load_triforce()
        template = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
        project = template.replace("| Worker | OpenCode |", "| Worker | Cursor |")
        merged = tri.merge_agents(template, project)
        self.assertIn("| Worker | Cursor | `.agents/roles/worker.md` |", merged)
        self.assertNotIn("| Worker | OpenCode |", merged)

    def test_kept_table_matches_columns_ignoring_case(self) -> None:
        tri = self.load_triforce()
        template = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
        legacy = template.replace(
            "| Role | Tool | Role file | Role profile | Spec gate hook |\n"
            "| --- | --- | --- | --- | --- |\n"
            "| Planner | Claude Code | `.agents/roles/planner.md` | `.claude/agents/tpo.md` | `.claude/settings.json` |\n"
            "| Worker | OpenCode | `.agents/roles/worker.md` | `.opencode/agents/worker.md` | `.opencode/plugins/spec-gate.js` |\n"
            "| Reviewer | Codex | `.agents/roles/reviewer.md` | `.codex/agents/reviewer.toml` | `.codex/hooks.json` |\n",
            "| role | tool | role profile | spec gate hook |\n"
            "| --- | --- | --- | --- |\n"
            "| Planner | Claude Code | `.claude/agents/tpo.md` | `.claude/settings.json` |\n"
            "| Worker | Cursor | `.custom/worker.md` | `.custom/gate.js` |\n"
            "| Reviewer | Codex | `.codex/agents/reviewer.toml` | `.codex/hooks.json` |\n",
        )
        merged = tri.merge_agents(template, legacy)
        self.assertIn("| Role | Tool | Role file | Role profile | Spec gate hook |", merged)
        self.assertIn("| Worker | Cursor | `.agents/roles/worker.md` | `.custom/worker.md` | `.custom/gate.js` |", merged)
        self.assertNotIn("| Worker | OpenCode |", merged)
        self.assertNotIn("| role | tool |", merged)

    def test_kept_table_keeps_blank_project_cells(self) -> None:
        tri = self.load_triforce()
        template = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
        legacy = template.replace(
            "| Role | Tool | Role file | Role profile | Spec gate hook |\n"
            "| --- | --- | --- | --- | --- |\n"
            "| Planner | Claude Code | `.agents/roles/planner.md` | `.claude/agents/tpo.md` | `.claude/settings.json` |\n"
            "| Worker | OpenCode | `.agents/roles/worker.md` | `.opencode/agents/worker.md` | `.opencode/plugins/spec-gate.js` |\n"
            "| Reviewer | Codex | `.agents/roles/reviewer.md` | `.codex/agents/reviewer.toml` | `.codex/hooks.json` |\n",
            "| Role | Tool | Role profile | Spec gate hook |\n"
            "| --- | --- | --- | --- |\n"
            "| Planner | Claude Code | `.claude/agents/tpo.md` | `.claude/settings.json` |\n"
            "| Worker |  | `.custom/worker.md` | `.custom/gate.js` |\n"
            "| Reviewer | Codex | `.codex/agents/reviewer.toml` | `.codex/hooks.json` |\n",
        )
        merged = tri.merge_agents(template, legacy)
        self.assertIn("| Worker |  | `.agents/roles/worker.md` | `.custom/worker.md` | `.custom/gate.js` |", merged)
        self.assertNotIn("| Worker | OpenCode |", merged)

    def test_kept_table_uses_template_row_order(self) -> None:
        tri = self.load_triforce()
        template = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
        legacy = template.replace(
            "| Role | Tool | Role file | Role profile | Spec gate hook |\n"
            "| --- | --- | --- | --- | --- |\n"
            "| Planner | Claude Code | `.agents/roles/planner.md` | `.claude/agents/tpo.md` | `.claude/settings.json` |\n"
            "| Worker | OpenCode | `.agents/roles/worker.md` | `.opencode/agents/worker.md` | `.opencode/plugins/spec-gate.js` |\n"
            "| Reviewer | Codex | `.agents/roles/reviewer.md` | `.codex/agents/reviewer.toml` | `.codex/hooks.json` |\n",
            "| Role | Tool | Role file | Role profile | Spec gate hook | Notes |\n"
            "| --- | --- | --- | --- | --- | --- |\n"
            "| Reviewer | Codex | `.agents/roles/reviewer.md` | `.codex/agents/reviewer.toml` | `.codex/hooks.json` | keep |\n"
            "| Worker | Cursor | `.agents/roles/custom-worker.md` | `.custom/worker.md` | `.custom/gate.js` | keep |\n"
            "| Planner | Claude Code | `.agents/roles/planner.md` | `.claude/agents/tpo.md` | `.claude/settings.json` | keep |\n"
            "| Advisor | none | `.agents/roles/advisor.md` |  |  | extra |\n",
        )
        merged = tri.merge_agents(template, legacy)
        planner = merged.index("| Planner | Claude Code | `.agents/roles/planner.md` |")
        worker = merged.index("| Worker | Cursor | `.agents/roles/custom-worker.md` | `.custom/worker.md` |")
        reviewer = merged.index("| Reviewer | Codex | `.agents/roles/reviewer.md` |")
        advisor = merged.index("| Advisor | none | `.agents/roles/advisor.md` |  |  |")
        self.assertLess(planner, worker)
        self.assertLess(worker, reviewer)
        self.assertLess(reviewer, advisor)
        self.assertNotIn("| Notes |", merged)
        self.assertNotIn("| Advisor | none | `.agents/roles/advisor.md` |  |  | extra |", merged)

    def test_project_commands_rebuild_when_header_differs(self) -> None:
        tri = self.load_triforce()
        template = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
        project = template.replace(
            "| Purpose | Command |\n"
            "| --- | --- |\n"
            "| Install / setup | _not set_ |\n"
            "| Format check | _not set_ |\n"
            "| Lint (fast) | _not set_ |\n"
            "| Unit tests (fast) | _not set_ |\n"
            "| Full test suite | _not set_ |\n"
            "| Build / run | _not set_ |\n",
            "| purpose | command | notes |\n"
            "| --- | --- | --- |\n"
            "| Lint (fast) | `echo lint-ran` | keep |\n"
            "| Format check |  | keep |\n"
            "| Custom step | `echo custom` | keep |\n",
        )
        merged = tri.merge_agents(template, project)
        self.assertIn("| Purpose | Command |", merged)
        self.assertIn("| Lint (fast) | `echo lint-ran` |", merged)
        self.assertIn("| Format check |  |", merged)
        self.assertIn("| Install / setup | _not set_ |", merged)
        self.assertIn("| Custom step | `echo custom` |", merged)
        self.assertNotIn("| purpose | command | notes |", merged)
        self.assertLess(merged.index("| Install / setup | _not set_ |"), merged.index("| Custom step | `echo custom` |"))

    def test_project_commands_keeps_escaped_pipe_in_command(self) -> None:
        tri = self.load_triforce()
        template = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
        project = template.replace(
            "| Purpose | Command |\n"
            "| --- | --- |\n"
            "| Install / setup | _not set_ |\n"
            "| Format check | _not set_ |\n"
            "| Lint (fast) | _not set_ |\n"
            "| Unit tests (fast) | _not set_ |\n"
            "| Full test suite | _not set_ |\n"
            "| Build / run | _not set_ |\n",
            "| purpose | command | notes |\n"
            "| --- | --- | --- |\n"
            "| Lint (fast) | `echo lint-ran \\| tee /tmp/lint.out` | keep |\n"
            "| Format check | `printf 'a\\|b' \\| cat` | keep |\n",
        )
        merged = tri.merge_agents(template, project)
        self.assertIn("| Lint (fast) | `echo lint-ran \\| tee /tmp/lint.out` |", merged)
        self.assertIn("| Format check | `printf 'a\\|b' \\| cat` |", merged)
        self.assertEqual(
            tri.project_commands(merged)["lint (fast)"],
            "echo lint-ran | tee /tmp/lint.out",
        )
        self.assertNotIn("| Lint (fast) | `echo lint-ran \\ |", merged)

    def test_tool_bindings_keeps_escaped_pipe_in_cell(self) -> None:
        tri = self.load_triforce()
        template = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
        legacy = template.replace(
            "| Role | Tool | Role file | Role profile | Spec gate hook |\n"
            "| --- | --- | --- | --- | --- |\n"
            "| Planner | Claude Code | `.agents/roles/planner.md` | `.claude/agents/tpo.md` | `.claude/settings.json` |\n"
            "| Worker | OpenCode | `.agents/roles/worker.md` | `.opencode/agents/worker.md` | `.opencode/plugins/spec-gate.js` |\n"
            "| Reviewer | Codex | `.agents/roles/reviewer.md` | `.codex/agents/reviewer.toml` | `.codex/hooks.json` |\n",
            "| role | tool | role profile | spec gate hook |\n"
            "| --- | --- | --- | --- |\n"
            "| Planner | Claude Code | `.claude/agents/tpo.md` | `.claude/settings.json` |\n"
            "| Worker | Cursor \\| local | `.custom/worker.md` | `.custom/gate.js` |\n"
            "| Reviewer | Codex | `.codex/agents/reviewer.toml` | `.codex/hooks.json` |\n",
        )
        merged = tri.merge_agents(template, legacy)
        self.assertIn(
            "| Worker | Cursor \\| local | `.agents/roles/worker.md` | `.custom/worker.md` | `.custom/gate.js` |",
            merged,
        )
        self.assertNotIn("| Worker | Cursor \\ |", merged)

    def test_tool_bindings_keeps_final_escaped_pipe(self) -> None:
        tri = self.load_triforce()
        template = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
        closed = template.replace(
            "| Role | Tool | Role file | Role profile | Spec gate hook |\n"
            "| --- | --- | --- | --- | --- |\n"
            "| Planner | Claude Code | `.agents/roles/planner.md` | `.claude/agents/tpo.md` | `.claude/settings.json` |\n"
            "| Worker | OpenCode | `.agents/roles/worker.md` | `.opencode/agents/worker.md` | `.opencode/plugins/spec-gate.js` |\n"
            "| Reviewer | Codex | `.agents/roles/reviewer.md` | `.codex/agents/reviewer.toml` | `.codex/hooks.json` |\n",
            "| role | tool | role profile | spec gate hook |\n"
            "| --- | --- | --- | --- |\n"
            "| Planner | Claude Code | `.claude/agents/tpo.md` | `.claude/settings.json` |\n"
            "| Worker | Cursor | `.custom/worker.md` | Local \\| |\n"
            "| Reviewer | Codex | `.codex/agents/reviewer.toml` | `.codex/hooks.json` |\n",
        )
        opened = closed.replace(
            "| role | tool | role profile | spec gate hook |\n"
            "| --- | --- | --- | --- |\n"
            "| Planner | Claude Code | `.claude/agents/tpo.md` | `.claude/settings.json` |\n"
            "| Worker | Cursor | `.custom/worker.md` | Local \\| |\n"
            "| Reviewer | Codex | `.codex/agents/reviewer.toml` | `.codex/hooks.json` |\n",
            "| role | tool | role profile | spec gate hook\n"
            "| --- | --- | --- | ---\n"
            "| Planner | Claude Code | `.claude/agents/tpo.md` | `.claude/settings.json`\n"
            "| Worker | Cursor | `.custom/worker.md` | Local \\|\n"
            "| Reviewer | Codex | `.codex/agents/reviewer.toml` | `.codex/hooks.json`\n",
        )
        for project in (closed, opened):
            merged = tri.merge_agents(template, project)
            self.assertIn(
                "| Worker | Cursor | `.agents/roles/worker.md` | `.custom/worker.md` | Local \\| |",
                merged,
            )
            self.assertNotIn("| Local \\ |", merged)

    def test_project_commands_keeps_final_escaped_pipe_without_closing_delimiter(self) -> None:
        tri = self.load_triforce()
        template = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
        project = template.replace(
            "| Purpose | Command |\n"
            "| --- | --- |\n"
            "| Install / setup | _not set_ |\n"
            "| Format check | _not set_ |\n"
            "| Lint (fast) | _not set_ |\n"
            "| Unit tests (fast) | _not set_ |\n"
            "| Full test suite | _not set_ |\n"
            "| Build / run | _not set_ |\n",
            "| purpose | command\n"
            "| --- | ---\n"
            "| Lint (fast) | echo lint-ran \\| cat \\|\n",
        )
        merged = tri.merge_agents(template, project)
        self.assertIn("| Lint (fast) | echo lint-ran \\| cat \\| |", merged)
        self.assertNotIn("| Lint (fast) | echo lint-ran \\| cat \\ |", merged)

    def test_agents_choosing_a_role(self) -> None:
        text = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
        self.assertTrue(text.startswith("# Project Engineering & Spec Workflow Rules\n"))
        self.assertIn("> If `.triforce/TEMPLATE.md` exists", text.splitlines()[2])
        self.assertLess(text.index("## Choosing a role"), text.index("## Roles"))
        self.assertIn("Taking the Worker role.", text)
        self.assertIn("Welcome to <project>. Which role should I take in this session?", text)
        self.assertIn("switch to Reviewer", text)
        self.assertIn("**Advisor:**", text)
        self.assertIn("| Role | Tool | Role file | Role profile | Spec gate hook |", text)
        self.assertIn("`.agents/roles/planner.md`", text)
        self.assertIn("subagent", text)
        self.assertIn("non-interactive", text)
        self.assertIn("If the role is still not clear, it takes the Advisor role", text)
        self.assertIn('A headless "next issue" takes the Worker role', text)
        self.assertIn('a headless "review PR 12" takes the Reviewer role', text)
        self.assertIn('a headless "hi" takes Advisor', text)
        self.assertNotIn("whose prompt names no role takes the Advisor role", text)
        self.assertIn("fix the login bug", text)
        self.assertIn("refuse to review that pull request", text)
        self.assertIn("declines and offers to switch roles", text)
        self.assertNotRegex(text, re.compile(r"find your tool in this table", re.I))

    def test_reviewer_role_keeps_severities(self) -> None:
        text = (ROLE_DIR / "reviewer.md").read_text(encoding="utf-8")
        self.assertIn("**must-fix** blocks approval", text)
        self.assertIn("**should-fix** is the Owner's call", text)
        self.assertIn("**nice-to-fix** never blocks", text)
        self.assertIn("approve when there are no must-fix findings and CI has finished green", text)
        self.assertIn("With only should-fix or nice-to-fix findings, approve and list the should-fix findings", text)

    def test_reviewer_role_describes_format_and_rereview(self) -> None:
        text = (ROLE_DIR / "reviewer.md").read_text(encoding="utf-8")
        self.assertIn("1 must-fix · 2 should-fix · 0 nice-to-fix", text)
        self.assertIn("severity, file, lines, finding, required fix", text)
        self.assertIn("verification evidence: the commands run and their results", text)
        self.assertIn("Mark a finding `pattern`", text)
        self.assertIn("Each inline comment starts with the finding's severity", text)
        self.assertIn("scripts/triforce ci <n>", text)
        self.assertIn("Read the full diff against the default branch, not just the new commits", text)
        self.assertIn("Confirm each claimed fix in the code at the new head", text)
        self.assertIn("approve without adding new scope", text)
        self.assertIn("If the Worker disputes a finding", text)
        self.assertIn("temporary worktree outside the repository", text)
        self.assertIn("skip local checks and say so under verification evidence", text)
        self.assertIn("cheaper subagent where the tool supports one", text)
        self.assertIn("same format and severities", text)
        self.assert_upgrade_branches(text)
        self.assertLess(text.index("a rollup line"), text.index("a findings table"))
        self.assertLess(text.index("a findings table"), text.index("verification evidence"))
        self.assertLess(text.index("verification evidence"), text.index("a short summary"))

    def test_gate_issues_are_described(self) -> None:
        agents = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
        planner = (ROLE_DIR / "planner.md").read_text(encoding="utf-8")
        reviewer = (ROLE_DIR / "reviewer.md").read_text(encoding="utf-8")
        skill = (ROOT / ".agents" / "skills" / "spec-workflow" / "SKILL.md").read_text(encoding="utf-8")
        docs = (ROOT / "docs" / "triforce.md").read_text(encoding="utf-8")
        self.assertIn("| Gate | Planner or Reviewer |", agents)
        self.assertIn('start issue <n>', agents)
        self.assertIn("outcome words", agents)
        self.assertIn("you're the Planner, start issue", agents)
        self.assertIn("you're the Reviewer, start issue", agents)
        self.assertIn('A bare "start issue <n>" does not choose a role', agents)
        self.assertIn("you're the Planner, start issue 12", docs)
        self.assertIn("you're the Reviewer, start issue 12", docs)
        self.assertIn('A bare "start issue 12" does not choose a role', docs)
        self.assertNotIn('Tell the Planner or the Reviewer "start issue', docs)
        self.assertIn("the question to answer", planner)
        self.assertIn("the evidence required", planner)
        self.assertIn("the outcome words", planner)
        self.assertIn("`gate` label", planner)
        self.assertIn("you're the Planner, start issue <n>", planner)
        self.assertIn("outcome words", reviewer)
        self.assertIn("you're the Reviewer, start issue <n>", reviewer)
        self.assertIn("Use PR verdicts (`approve` / `changes`) only on pull requests", reviewer)
        self.assertIn("the question, the evidence required and the outcome words", skill)
        self.assertIn("`gate` label", skill)
        self.assertIn("you're the Planner, start issue <n>", skill)

    def test_agents_and_docs_match_reviewer_role(self) -> None:
        agents = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
        docs = (ROOT / "docs" / "triforce.md").read_text(encoding="utf-8")
        for text in (agents, docs):
            self.assertIn("must-fix", text)
            self.assertIn("rollup", text)
            self.assertIn("findings table", text)
            self.assertIn("verification evidence", text)
            self.assertIn("scripts/triforce ci", text)
            self.assertIn("confirm", text.lower())
        self.assertIn("short summary", agents)
        self.assertIn("short summary", docs)
        self.assertIn("should-fix", docs)
        self.assertIn("`pattern`", docs)
        self.assertIn("without adding new scope", docs)
        self.assert_upgrade_branches(agents)
        self.assert_upgrade_branches(docs)

    def names_branch(self, text: str, branch: str) -> bool:
        return re.search(rf"(?<![A-Za-z0-9_/-]){re.escape(branch)}(?![A-Za-z0-9_/-])", text) is not None

    def assert_upgrade_branches(self, text: str) -> None:
        branch = self.load_triforce().UPGRADE_BRANCH
        self.assertTrue(self.names_branch(text, branch), branch)
        self.assertIn(f"{branch}-<sha>", text)
        self.assertFalse(self.names_branch(f"from a `{branch}-<sha>` branch", branch), branch)


if __name__ == "__main__":
    unittest.main()

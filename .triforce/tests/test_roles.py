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

    def test_upgrade_ships_role_files(self) -> None:
        import importlib.machinery
        import importlib.util
        loader = importlib.machinery.SourceFileLoader("triforce_script", str(ROOT / "scripts" / "triforce"))
        module = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
        loader.exec_module(module)
        self.assertIn(".agents/roles/", module.UPGRADE_FILES)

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
        self.assertIn("fix the login bug", text)
        self.assertIn("refuse to review that pull request", text)
        self.assertIn("declines and offers to switch roles", text)
        self.assertNotRegex(text, re.compile(r"find your tool in this table", re.I))


if __name__ == "__main__":
    unittest.main()

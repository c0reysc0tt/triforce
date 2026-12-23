"""Review lessons, the Worker self-check, and the Planner's lesson updates."""

from __future__ import annotations

import importlib.machinery
import importlib.util
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
LESSONS = ROOT / "docs" / "review-lessons.md"
WORKER = ROOT / ".agents" / "roles" / "worker.md"
PLANNER = ROOT / ".agents" / "roles" / "planner.md"
DOCS = ROOT / "docs" / "triforce.md"
TOOL_NAMES = ("claude", "opencode", "codex", "cursor")
LANGUAGE_APIS = (
    "python", "javascript", "typescript", "java", "rust", "golang", "node.js",
    "npm", "fetch(", "Promise", "async/await", "pytest", "unittest",
)
STARTER_LESSONS = (
    "Fail closed",
    "Cross-check related values",
    "Test data must exercise the real constraint",
    "Stale async results",
    "Docs match the code",
    "Never destroy what Git can't give back",
)


def load_triforce():
    loader = importlib.machinery.SourceFileLoader("triforce_script", str(ROOT / "scripts" / "triforce"))
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
    loader.exec_module(module)
    return module


def lesson_sections(text: str) -> dict[str, str]:
    sections: dict[str, str] = {}
    current = None
    lines: list[str] = []
    for line in text.splitlines():
        if line.startswith("## "):
            if current is not None:
                sections[current] = "\n".join(lines)
            current = line[3:].strip()
            lines = []
        elif current is not None:
            lines.append(line)
    if current is not None:
        sections[current] = "\n".join(lines)
    return sections


class ReviewLessons(unittest.TestCase):
    def test_starter_lessons_each_have_a_self_check(self) -> None:
        self.assertTrue(LESSONS.is_file())
        text = LESSONS.read_text(encoding="utf-8")
        sections = lesson_sections(text)
        for title in STARTER_LESSONS:
            self.assertIn(title, sections, title)
            body = sections[title]
            self.assertTrue(body.strip(), title)
            self.assertRegex(body, r"(?im)^Self-check:\s+\S")

    def test_lessons_name_no_tool_or_language_api(self) -> None:
        text = LESSONS.read_text(encoding="utf-8")
        for name in TOOL_NAMES:
            self.assertIsNone(re.search(rf"\b{name}\b", text, re.I), name)
        lowered = text.lower()
        for api in LANGUAGE_APIS:
            self.assertNotIn(api.lower(), lowered, api)

    def test_upgrade_does_not_ship_review_lessons(self) -> None:
        triforce = load_triforce()
        self.assertNotIn("docs/review-lessons.md", triforce.UPGRADE_FILES)
        self.assertFalse(any(entry == "docs/" or entry == "docs" for entry in triforce.UPGRADE_FILES))
        self.assertIn("docs/review-lessons.md", triforce.UPGRADE_CREATE_ONLY)

    def test_worker_role_requires_self_check_and_subagent_guidance(self) -> None:
        text = WORKER.read_text(encoding="utf-8")
        self.assertIn("docs/review-lessons.md", text)
        self.assertIn("self-check", text)
        self.assertIn("Before opening or updating a pull request", text)
        self.assertIn("list any lesson that did not apply and why", text)
        self.assertIn('A bare "done" is not enough when a lesson did not apply', text)
        self.assertIn("explicitly cheaper model", text)
        self.assertIn("rather than letting it inherit the parent's", text)
        self.assertIn("never hand them safety-critical logic", text)
        self.assertIn("validation gates, fail-closed error handling, state machines, permission or policy checks", text)
        self.assertIn("scaffolding, repetitive tests whose assertions the parent has designed, bulk renames, searching, and refactors that are fully specified", text)

    def test_planner_role_describes_adding_lessons(self) -> None:
        text = PLANNER.read_text(encoding="utf-8")
        self.assertIn("docs/review-lessons.md", text)
        self.assertIn("when the Owner asks", text)
        self.assertIn("tagged `pattern`", text)
        self.assertIn("short and general", text)
        self.assertIn("extend that lesson instead of adding a near-duplicate", text)

    def test_workflow_docs_mention_the_self_check(self) -> None:
        text = DOCS.read_text(encoding="utf-8")
        self.assertIn("review-lessons.md", text)
        self.assertIn("self-check", text)


if __name__ == "__main__":
    unittest.main()

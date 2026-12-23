"""Tests for .github/workflows/review-label.yml, running its real shell step."""

from __future__ import annotations

import json
import os
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
WORKFLOW = ROOT / ".github" / "workflows" / "review-label.yml"
FAKE_GH = Path(__file__).resolve().parent / "fake_gh.py"
HEAD_A = "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
HEAD_B = "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"


def extract_run_script(text: str) -> str:
    lines = text.splitlines()
    for index, line in enumerate(lines):
        if line.strip() != "run: |":
            continue
        body = []
        indent = None
        for follow in lines[index + 1:]:
            if not follow.strip():
                body.append("")
                continue
            spaces = len(follow) - len(follow.lstrip(" "))
            if indent is None:
                indent = spaces
            if spaces < indent:
                break
            body.append(follow[indent:])
        return "\n".join(body) + "\n"
    raise AssertionError("review-label.yml has no run: | step")


def verdict_body(verdict: str, sha: str, ending: str = "\n") -> str:
    return f"Looks good.\n\nVerdict: {verdict}\nReviewed head: {sha}{ending}"


def review(review_id: int, submitted: str, body: str) -> dict:
    return {"id": review_id, "submitted_at": submitted, "body": body, "state": "COMMENTED"}


class ReviewLabelWorkflow(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(lambda: __import__("shutil").rmtree(self.tmp, True))
        self.bin = self.tmp / "bin"
        self.bin.mkdir()
        gh = self.bin / "gh"
        gh.write_text(f"#!/bin/sh\nexec {sys.executable} {FAKE_GH} \"$@\"\n")
        gh.chmod(gh.stat().st_mode | stat.S_IEXEC)
        self.state_file = self.tmp / "state.json"
        self.log = self.tmp / "gh.log"
        self.script = extract_run_script(WORKFLOW.read_text(encoding="utf-8"))
        self.workflow = WORKFLOW.read_text(encoding="utf-8")

    def run_step(self, state: dict) -> subprocess.CompletedProcess:
        self.state_file.write_text(json.dumps(state))
        if self.log.exists():
            self.log.unlink()
        env = {
            **os.environ,
            "PATH": f"{self.bin}{os.pathsep}{os.environ.get('PATH', '')}",
            "FAKE_GH_STATE": str(self.state_file),
            "FAKE_GH_LOG": str(self.log),
            "GH_TOKEN": "test-token",
            "PR": "12",
            "REPO": "owner/app",
        }
        return subprocess.run(["bash", "-c", self.script], cwd=self.tmp, capture_output=True,
                              text=True, env=env)

    def calls(self) -> list[dict]:
        if not self.log.exists():
            return []
        return [json.loads(line) for line in self.log.read_text().splitlines()]

    def labels_after(self) -> list[str]:
        return json.loads(self.state_file.read_text()).get("pr_labels", [])

    def base_state(self, **extra) -> dict:
        state = {
            "repo": "owner/app",
            "head": HEAD_B,
            "pr_labels": ["review-approved"],
            "reviews": [],
        }
        state.update(extra)
        return state

    def test_workflow_triggers_and_permissions(self) -> None:
        self.assertIn("types: [synchronize, labeled]", self.workflow)
        self.assertNotIn("github.event.pull_request.labels", self.workflow)
        self.assertNotIn("actions/checkout", self.workflow)
        self.assertNotIn("scripts/triforce", self.workflow)
        self.assertNotIn("${{", self.script)
        self.assertIn("pull-requests: write", self.workflow)
        self.assertIn("issues: write", self.workflow)
        self.assertNotIn("contents:", self.workflow)

    def test_stale_approval_removed_when_script_dies_after_labelling(self) -> None:
        result = self.run_step(self.base_state(
            reviews=[review(1, "2026-01-01T00:00:00Z", verdict_body("APPROVE", HEAD_A))],
        ))
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        self.assertNotIn("review-approved", self.labels_after())
        self.assertFalse(any("--add-label" in call["args"] for call in self.calls()))

    def test_late_cleanup_keeps_approval_of_new_head(self) -> None:
        result = self.run_step(self.base_state(
            reviews=[
                review(1, "2026-01-01T00:00:00Z", verdict_body("APPROVE", HEAD_A)),
                review(2, "2026-01-02T00:00:00Z", verdict_body("APPROVE", HEAD_B)),
            ],
        ))
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        self.assertIn("review-approved", self.labels_after())
        self.assertFalse(any("--remove-label" in call["args"] for call in self.calls()))

    def test_latest_changes_requested_for_head_is_not_approved(self) -> None:
        result = self.run_step(self.base_state(
            reviews=[
                review(1, "2026-01-01T00:00:00Z", verdict_body("APPROVE", HEAD_B)),
                review(2, "2026-01-02T00:00:00Z", verdict_body("CHANGES REQUESTED", HEAD_B)),
            ],
        ))
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        self.assertNotIn("review-approved", self.labels_after())

    def test_hand_added_label_without_record_is_removed(self) -> None:
        result = self.run_step(self.base_state(reviews=[]))
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        self.assertNotIn("review-approved", self.labels_after())

    def test_other_label_event_leaves_valid_approval(self) -> None:
        result = self.run_step(self.base_state(
            pr_labels=["review-approved", "bug"],
            reviews=[review(1, "2026-01-01T00:00:00Z", verdict_body("APPROVE", HEAD_B))],
        ))
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        self.assertEqual(self.labels_after(), ["review-approved", "bug"])

    def test_missing_label_is_left_alone(self) -> None:
        result = self.run_step(self.base_state(pr_labels=["bug"], reviews=[]))
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        self.assertEqual(self.labels_after(), ["bug"])
        self.assertFalse(any("--remove-label" in call["args"] for call in self.calls()))

    def test_already_removed_label_still_succeeds(self) -> None:
        result = self.run_step(self.base_state(reviews=[], drop_label_before_remove=True))
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        self.assertNotIn("review-approved", self.labels_after())

    def test_reviews_are_fetched_before_head(self) -> None:
        result = self.run_step(self.base_state(
            reviews=[review(1, "2026-01-01T00:00:00Z", verdict_body("APPROVE", HEAD_B))],
        ))
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        kinds = []
        for call in self.calls():
            args = call["args"]
            if args and args[0] == "api" and any("/reviews" in token for token in args):
                kinds.append("reviews")
            elif args[:2] == ["pr", "view"] and "headRefOid" in args:
                kinds.append("head")
        self.assertIn("reviews", kinds)
        self.assertIn("head", kinds)
        self.assertLess(kinds.index("reviews"), kinds.index("head"))

    def test_latest_record_across_pages(self) -> None:
        fillers = [review(i, f"2026-01-01T00:00:{i % 60:02d}Z", "ordinary review") for i in range(1, 100)]
        result = self.run_step(self.base_state(
            reviews=[
                review(1, "2026-01-01T00:00:00Z", verdict_body("CHANGES REQUESTED", HEAD_B)),
                *fillers,
                review(200, "2026-01-03T00:00:00Z", verdict_body("APPROVE", HEAD_B)),
            ],
        ))
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        self.assertIn("review-approved", self.labels_after())
        pages = [call["args"] for call in self.calls()
                 if call["args"] and call["args"][0] == "api"
                 and any("/reviews" in token for token in call["args"])]
        self.assertGreaterEqual(len(pages), 2)

    def test_crlf_and_trailing_whitespace_still_count(self) -> None:
        body = f"Looks good.\r\n\r\nVerdict: APPROVE\r\nReviewed head: {HEAD_B}  \r\n"
        result = self.run_step(self.base_state(reviews=[review(1, "2026-01-01T00:00:00Z", body)]))
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        self.assertIn("review-approved", self.labels_after())

    def test_verdict_text_in_the_middle_is_not_a_record(self) -> None:
        body = verdict_body("APPROVE", HEAD_B) + "\nextra comment\n"
        result = self.run_step(self.base_state(reviews=[review(1, "2026-01-01T00:00:00Z", body)]))
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        self.assertNotIn("review-approved", self.labels_after())

    def test_unreadable_reviews_fail_without_removing_label(self) -> None:
        result = self.run_step(self.base_state(reviews_fail=True))
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("review-approved", self.labels_after())

    def test_unreadable_head_fails_without_removing_label(self) -> None:
        result = self.run_step(self.base_state(pr_view_fail_fields=["headRefOid"]))
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("review-approved", self.labels_after())

    def test_unreadable_labels_fail_without_removing_label(self) -> None:
        result = self.run_step(self.base_state(pr_view_fail_fields=["labels"]))
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("review-approved", self.labels_after())


if __name__ == "__main__":
    unittest.main()

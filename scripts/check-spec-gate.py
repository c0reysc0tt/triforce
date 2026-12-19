#!/usr/bin/env python3
"""Spec gate for the file edits of every agent tool in AGENTS.md Tool Bindings.

In a gated repository (one containing scripts/check-spec-gate.py):
- edits under specs/ and docs/ are allowed on any branch;
- any other edit needs branch feat/<issue>-<slug> and non-blank
  specs/<slug>/requirements.md, design.md and tasks.md in that worktree.
Paths outside a gated repository are allowed. Each target is judged by the
worktree that contains it, so linked worktrees work.

Template mode: in the Triforce template repository itself (.triforce/TEMPLATE.md
exists and origin is its template_repo) every edit is allowed. A copy with any
other origin is gated, and block messages say to run scripts/init-project.

Input: hook JSON on stdin, or `--path <paths...>`. Exit 2 blocks the edit.
See specs/spec-gate/ for the full rule.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path

FREE_DIRS = ("specs", "docs")
SPEC_FILES = ("requirements.md", "design.md", "tasks.md")
BRANCH_RE = re.compile(r"^feat/(\d+)-([a-z0-9][a-z0-9-]*)$")
GATE_MARKER = Path("scripts") / "check-spec-gate.py"
TEMPLATE_MARKER = Path(".triforce") / "TEMPLATE.md"
TEMPLATE_REPO_RE = re.compile(r"^template_repo:\s*(\S+)\s*$", re.MULTILINE)
GITHUB_SLUG_RE = re.compile(r"github\.com[:/]+([^/\s]+/[^/\s]+?)(?:\.git)?/?$")
INIT_HINT = (
    " This repository still has the Triforce template marker: run"
    " scripts/init-project to finish setting it up."
)
PATH_KEYS = ("file_path", "filePath", "path", "notebook_path", "notebookPath")
PATCH_KEYS = ("patchText", "patch", "command")
PATCH_MARKERS = (
    "*** Add File:",
    "*** Update File:",
    "*** Delete File:",
    "*** Move File:",
    "*** Move to:",
)


class Blocked(Exception):
    pass


def git(*args: str, cwd: Path) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(["git", "-C", str(cwd), *args], capture_output=True, text=True)
    except OSError as error:
        raise Blocked(f"could not run git ({error}).")


def worktree_root(target: Path) -> Path | None:
    directory = target
    while not directory.is_dir():
        directory = directory.parent
    result = git("rev-parse", "--show-toplevel", cwd=directory)
    if result.returncode != 0:
        return None
    return Path(result.stdout.strip()).resolve()


def current_branch(root: Path) -> str | None:
    result = git("symbolic-ref", "--short", "-q", "HEAD", cwd=root)
    if result.returncode == 0:
        return result.stdout.strip()
    if result.returncode == 1:
        return None  # detached HEAD
    raise Blocked(f"could not read the branch of {root}: {result.stderr.strip()}")


def missing_spec_files(root: Path, slug: str) -> list[str]:
    missing = []
    for name in SPEC_FILES:
        path = root / "specs" / slug / name
        try:
            ok = path.is_file() and path.read_text(encoding="utf-8").strip() != ""
        except (OSError, UnicodeDecodeError):
            ok = False
        if not ok:
            missing.append(f"specs/{slug}/{name}")
    return missing


def github_slug(url: str) -> str | None:
    match = GITHUB_SLUG_RE.search(url.strip())
    return match.group(1).lower() if match else None


def template_state(root: Path) -> str:
    """Return "template", "uninitialised" (marker in a copy) or "project"."""
    marker = root / TEMPLATE_MARKER
    if not marker.is_file():
        return "project"
    try:
        found = TEMPLATE_REPO_RE.search(marker.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError):
        found = None
    origin = git("remote", "get-url", "origin", cwd=root)
    if found and origin.returncode == 0 and github_slug(origin.stdout) == found.group(1).lower():
        return "template"
    return "uninitialised"


def check(target: Path) -> None:
    root = worktree_root(target)
    if root is None or not (root / GATE_MARKER).is_file():
        return
    state = template_state(root)
    if state == "template":
        return
    hint = INIT_HINT if state == "uninitialised" else ""
    relative = target.relative_to(root)
    if relative.parts and relative.parts[0] in FREE_DIRS:
        return

    branch = current_branch(root)
    match = BRANCH_RE.match(branch or "")
    if not match:
        shown = branch if branch is not None else "detached HEAD"
        raise Blocked(
            f"{relative} is outside specs/ and docs/, and {root.name} is on {shown}. "
            "Code changes need a feat/<issue>-<slug> branch (ideally its own worktree) "
            f"with a complete specs/<slug>/.{hint}"
        )

    missing = missing_spec_files(root, match.group(2))
    if missing:
        raise Blocked(
            f"branch {branch} needs a complete spec before editing {relative}. "
            f"Missing or blank: {', '.join(missing)}. Run the spec workflow first.{hint}"
        )


def targets_from_patch(text: str) -> list[str]:
    found = []
    for line in text.splitlines():
        stripped = line.strip()
        for prefix in PATCH_MARKERS:
            if stripped.startswith(prefix):
                path = stripped[len(prefix):].strip()
                if path:
                    found.append(path)
                break
    return found


def targets_from_hook(raw: str) -> tuple[list[str], Path]:
    if not raw.strip():
        raise Blocked("could not read hook input.")
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        raise Blocked("could not read hook input.")
    if not isinstance(data, dict) or not isinstance(data.get("tool_input"), dict):
        raise Blocked("could not find the file this edit would change.")

    tool_input = data["tool_input"]
    targets = []
    for key in PATH_KEYS:
        value = tool_input.get(key)
        if isinstance(value, str) and value.strip():
            targets.append(value.strip())
    for key in PATCH_KEYS:
        value = tool_input.get(key)
        if isinstance(value, str):
            targets.extend(targets_from_patch(value))

    cwd = data.get("cwd")
    base = Path(cwd) if isinstance(cwd, str) and cwd.strip() else Path(os.getcwd())
    return targets, base


def main() -> int:
    try:
        if len(sys.argv) >= 2 and sys.argv[1] == "--path":
            raw_targets = [arg.strip() for arg in sys.argv[2:] if arg.strip()]
            base = Path(os.getcwd())
        else:
            raw_targets, base = targets_from_hook(sys.stdin.read())
        if not raw_targets:
            raise Blocked("could not find the file this edit would change.")
        for raw in dict.fromkeys(raw_targets):
            check((base / raw).resolve())
    except Blocked as error:
        print(f"Spec gate: {error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())

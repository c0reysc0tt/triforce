#!/usr/bin/env python3
"""Block file edits until specs/ contains a non-empty markdown spec.

Edits whose every target is under specs/ are allowed. Missing hook input
and an edit that names no path are rejected.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

MARKER_PREFIXES = (
    "*** Add File:",
    "*** Update File:",
    "*** Delete File:",
    "*** Move File:",
    "*** Move to:",
)


def block(message: str) -> None:
    print(f"Spec gate: {message}", file=sys.stderr)
    raise SystemExit(2)


def git_root(start: Path) -> Path | None:
    current = start if start.is_dir() else start.parent
    for candidate in [current, *current.parents]:
        if (candidate / ".git").exists():
            return candidate
    return None


def script_root() -> Path:
    root = Path(__file__).resolve().parent.parent
    if not (root / ".git").exists():
        block("could not find the repository root.")
    return root


def add_target(targets: list[str], value: object) -> None:
    if isinstance(value, str) and value.strip():
        targets.append(value.strip())


def targets_from_patch(text: str) -> list[str]:
    found: list[str] = []
    for line in text.splitlines():
        stripped = line.strip()
        for prefix in MARKER_PREFIXES:
            if stripped.startswith(prefix):
                path = stripped[len(prefix) :].strip()
                if path:
                    found.append(path)
                break
    return found


def targets_from_hook(data: object) -> list[str]:
    if not isinstance(data, dict):
        block("could not read hook input.")
    tool_input = data.get("tool_input")
    if not isinstance(tool_input, dict):
        block("could not find the file this edit would change.")

    targets: list[str] = []
    for key in ("file_path", "filePath", "path", "notebook_path", "notebookPath"):
        add_target(targets, tool_input.get(key))
    for key in ("patchText", "patch", "command"):
        value = tool_input.get(key)
        if isinstance(value, str):
            targets.extend(targets_from_patch(value))
    if not targets:
        block("could not find the file this edit would change.")
    return targets


def resolve_target(root: Path, raw: str) -> Path:
    candidate = Path(raw)
    if not candidate.is_absolute():
        candidate = root / candidate
    return candidate.resolve()


def has_spec(root: Path) -> bool:
    specs = root / "specs"
    if not specs.is_dir():
        return False
    for path in specs.rglob("*.md"):
        if not path.is_file():
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except OSError:
            block(f"could not read {path}.")
        if text.strip():
            return True
    return False


def allow(root: Path, raw_targets: list[str]) -> None:
    if not raw_targets:
        block("could not find the file this edit would change.")

    relatives: list[Path] = []
    for raw in raw_targets:
        try:
            relatives.append(resolve_target(root, raw).relative_to(root))
        except ValueError:
            block("refusing an edit outside the repository.")

    if all(relative.parts and relative.parts[0] == "specs" for relative in relatives):
        return
    if has_spec(root):
        return
    block("create a non-empty markdown spec under specs/ before editing other files.")


def main() -> None:
    root = script_root()
    if len(sys.argv) >= 2 and sys.argv[1] == "--path":
        allow(root, [arg for arg in sys.argv[2:] if arg.strip()])
        return

    raw = sys.stdin.read()
    if not raw.strip():
        block("could not read hook input.")
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        block("could not read hook input.")

    cwd = data.get("cwd") if isinstance(data, dict) else None
    if isinstance(cwd, str) and cwd.strip():
        other = git_root(Path(cwd))
        if other is not None and other != root:
            block("hook input cwd is outside this repository.")

    allow(root, targets_from_hook(data))


if __name__ == "__main__":
    main()

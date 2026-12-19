"""Policy checks for the template's written rules, using the AST so comments and strings cannot hide a breach."""

from __future__ import annotations

import ast
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SHIPPED_SCRIPTS = (ROOT / "scripts" / "triforce", ROOT / "scripts" / "check-spec-gate.py")
ROLE_DIR = ROOT / ".agents" / "roles"
TOOL_NAMES = ("claude", "opencode", "codex", "cursor")
RETIRED_TERMS: tuple[str, ...] = ()
LIST_COMMANDS = {"list", "item-list"}
# Calls whose command or required flag cannot be read. Each entry is (file, function, reason).
UNREADABLE_ALLOWLIST = {
    ("scripts/triforce", "gh_json"): "forwards its arguments to gh(); callers of gh_json are checked",
}
# git worktree remove may appear only in these functions. The value names the ignored-file guard.
WORKTREE_REMOVE_FUNCS = {
    "remove_worktree": "callers consult ignored_files before removal",
    "cmd_upgrade": "ignored_files",
}


def shipped_files() -> list[Path]:
    listing = subprocess.run(
        ["git", "ls-files", "-z"], cwd=ROOT, check=True, capture_output=True,
    )
    files = []
    for name in listing.stdout.decode("utf-8").split("\0"):
        if not name or name == ".triforce" or name.startswith(".triforce/"):
            continue
        files.append(ROOT / name)
    return files


def parse_source(source: str, filename: str) -> ast.AST:
    tree = ast.parse(source, filename=filename)
    for node in ast.walk(tree):
        for child in ast.iter_child_nodes(node):
            child.parent = node  # type: ignore[attr-defined]
    tree.parent = None  # type: ignore[attr-defined]
    return tree


def enclosing_function(node: ast.AST) -> str | None:
    current = getattr(node, "parent", None)
    while current is not None:
        if isinstance(current, (ast.FunctionDef, ast.AsyncFunctionDef)):
            return current.name
        current = getattr(current, "parent", None)
    return None


def call_name(node: ast.Call) -> str | None:
    func = node.func
    if isinstance(func, ast.Name):
        return func.id
    if isinstance(func, ast.Attribute):
        return func.attr
    return None


def literal_str(node: ast.AST) -> str | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return None


def positional_info(call: ast.Call) -> tuple[list[str | None], bool]:
    """Readable positional strings (None if unreadable) and whether any argument is starred."""
    values: list[str | None] = []
    starred = False
    for arg in call.args:
        if isinstance(arg, ast.Starred):
            starred = True
            values.append(None)
        else:
            values.append(literal_str(arg))
    return values, starred


def cli_strings(call: ast.Call) -> list[str]:
    """Literal positional CLI arguments. Keyword values are not command flags."""
    values, _starred = positional_info(call)
    return [value for value in values if value is not None]


def breach(filename: str, node: ast.AST, rule: str) -> str:
    return f"{filename}:{getattr(node, 'lineno', 0)}: {rule}"


def allowed_unreadable(filename: str, node: ast.Call) -> bool:
    function = enclosing_function(node)
    return (filename, function) in UNREADABLE_ALLOWLIST


def looks_like_gh_executable(node: ast.AST) -> bool:
    if literal_str(node) == "gh":
        return True
    if isinstance(node, ast.Call) and call_name(node) == "get" and node.args:
        target = node.func
        if isinstance(target, ast.Attribute) and target.attr == "get":
            env = target.value
            if isinstance(env, ast.Attribute) and env.attr == "environ":
                key = literal_str(node.args[0])
                default = literal_str(node.args[1]) if len(node.args) > 1 else None
                return key == "TRIFORCE_GH" or default == "gh"
    return False


def check_direct_gh(tree: ast.AST, filename: str) -> list[str]:
    breaches = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        name = call_name(node)
        if name not in {"run", "Popen", "call", "check_call", "check_output"}:
            continue
        if not node.args:
            continue
        first = node.args[0]
        executable = None
        if isinstance(first, (ast.List, ast.Tuple)) and first.elts:
            executable = first.elts[0]
        elif literal_str(first) == "gh":
            executable = first
        if executable is None or not looks_like_gh_executable(executable):
            continue
        if enclosing_function(node) == "gh":
            continue
        breaches.append(breach(filename, node, "gh must be called through gh() or gh_json()"))
    return breaches


def git_uses_cwd_first(filename: str) -> bool:
    """check-spec-gate.py defines git(cwd, *args); other git() calls take the command first."""
    return Path(filename).name == "check-spec-gate.py"


def git_command_tokens(call: ast.Call, filename: str) -> tuple[list[str | None], bool] | None:
    """Positional git CLI arguments for the helper in this file.

    scripts/triforce and snippets use git(*args, cwd=...): the first positional
    argument is the command, never a working directory. scripts/check-spec-gate.py
    uses git(cwd, *args): the command is the second positional argument.
    Returns None when the command itself cannot be read.
    """
    values, starred = positional_info(call)
    if git_uses_cwd_first(filename):
        if len(values) < 2 or values[1] is None:
            return None
        return values[1:], starred
    if not values or values[0] is None:
        return None
    return values, starred


def check_list_limits(tree: ast.AST, filename: str) -> list[str]:
    breaches = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call) or call_name(node) not in {"gh", "gh_json"}:
            continue
        values, starred = positional_info(node)
        strings = cli_strings(node)
        is_list = any(value in LIST_COMMANDS for value in strings)
        command_readable = bool(values) and values[0] is not None and (
            len(values) == 1 or values[1] is not None or values[0] not in {"pr", "project", "issue", "repo", "label"}
        )
        if is_list:
            if "--limit" not in strings:
                breaches.append(breach(filename, node, "gh listing must pass --limit"))
            continue
        if not command_readable or (starred and not strings):
            if allowed_unreadable(filename, node):
                continue
            breaches.append(breach(filename, node, "gh listing command cannot be read"))
    return breaches


def check_merges(tree: ast.AST, filename: str) -> list[str]:
    breaches = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call) or call_name(node) != "git":
            continue
        parsed = git_command_tokens(node, filename)
        if parsed is None:
            if allowed_unreadable(filename, node):
                continue
            breaches.append(breach(filename, node, "git command cannot be read"))
            continue
        tokens, _starred = parsed
        strings = [value for value in tokens if value is not None]
        if strings and strings[0] == "rebase":
            breaches.append(breach(filename, node, "git rebase is not used"))
            continue
        if not strings or strings[0] != "merge":
            continue
        if "--abort" in strings:
            continue
        if "--no-overwrite-ignore" not in strings:
            breaches.append(breach(filename, node, "git merge must pass --no-overwrite-ignore"))
    return breaches


def check_worktree_remove(tree: ast.AST, filename: str) -> list[str]:
    breaches = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call) or call_name(node) != "git":
            continue
        parsed = git_command_tokens(node, filename)
        if parsed is None:
            continue
        tokens, _starred = parsed
        strings = [value for value in tokens if value is not None]
        if not strings or strings[0] != "worktree":
            continue
        if len(tokens) < 2 or tokens[1] is None:
            if allowed_unreadable(filename, node):
                continue
            breaches.append(breach(filename, node, "git worktree command cannot be read"))
            continue
        if tokens[1] != "remove":
            continue
        function = enclosing_function(node)
        if function not in WORKTREE_REMOVE_FUNCS:
            breaches.append(breach(filename, node, "git worktree remove is only allowed in "
                                   + ", ".join(sorted(WORKTREE_REMOVE_FUNCS))))
    return breaches


def check_script(path: Path) -> list[str]:
    filename = str(path.relative_to(ROOT)) if path.is_relative_to(ROOT) else path.name
    tree = parse_source(path.read_text(encoding="utf-8"), filename)
    return (check_direct_gh(tree, filename) + check_list_limits(tree, filename)
            + check_merges(tree, filename) + check_worktree_remove(tree, filename))


def check_source(source: str, filename: str = "snippet.py") -> list[str]:
    tree = parse_source(source, filename)
    return (check_direct_gh(tree, filename) + check_list_limits(tree, filename)
            + check_merges(tree, filename) + check_worktree_remove(tree, filename))


def tool_word_re() -> re.Pattern[str]:
    return re.compile(r"\b(" + "|".join(TOOL_NAMES) + r")\b", re.IGNORECASE)


def check_role_files(folder: Path) -> list[str]:
    if not folder.is_dir():
        return []
    breaches = []
    pattern = tool_word_re()
    for path in sorted(folder.rglob("*")):
        if not path.is_file():
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        for number, line in enumerate(text.splitlines(), 1):
            match = pattern.search(line)
            if match:
                breaches.append(f"{path}: {number}: role files name no tool ({match.group(1)})")
    return breaches


def whole_word_re(term: str) -> re.Pattern[str]:
    return re.compile(r"\b" + re.escape(term) + r"\b", re.IGNORECASE)


def check_retired_terms(paths: list[Path], terms: tuple[str, ...] | list[str]) -> list[str]:
    if not terms:
        return []
    breaches = []
    patterns = [(term, whole_word_re(term)) for term in terms]
    for path in paths:
        try:
            data = path.read_bytes()
        except OSError:
            continue
        if b"\0" in data:
            continue
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError:
            continue
        rel = str(path.relative_to(ROOT)) if path.is_relative_to(ROOT) else path.name
        for number, line in enumerate(text.splitlines(), 1):
            for term, pattern in patterns:
                if pattern.search(line):
                    breaches.append(f"{rel}:{number}: retired term {term}")
    return breaches


class Policy(unittest.TestCase):
    def test_shipped_scripts_follow_policy(self) -> None:
        breaches = []
        for path in SHIPPED_SCRIPTS:
            breaches.extend(check_script(path))
        self.assertEqual(breaches, [])

    def test_role_files_name_no_tool(self) -> None:
        self.assertEqual(check_role_files(ROLE_DIR), [])

    def test_no_retired_terms_in_shipped_files(self) -> None:
        self.assertEqual(check_retired_terms(shipped_files(), RETIRED_TERMS), [])

    def test_ci_workflow_has_no_template_checks_step(self) -> None:
        text = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
        self.assertNotIn("Template checks", text)
        self.assertNotIn("macos-latest", text)
        workflow = (ROOT / ".github" / "workflows" / "template-checks.yml").read_text(encoding="utf-8")
        self.assertIn("ubuntu-latest", workflow)
        self.assertIn("macos-latest", workflow)
        self.assertIn("3.9", workflow)
        self.assertIn("3.10", workflow)
        self.assertIn("shellcheck", workflow)
        self.assertIn("pyflakes", workflow)

    def test_list_limit_negative(self) -> None:
        source = 'gh("pr", "list", "--state", "open")\n'
        breaches = check_source(source)
        self.assertTrue(breaches)
        self.assertTrue(any("--limit" in item for item in breaches))

    def test_list_limit_unreadable_command_fails_closed(self) -> None:
        source = 'gh(*args)\n'
        self.assertTrue(check_source(source))

    def test_list_limit_allows_starred_when_flag_present(self) -> None:
        source = 'gh_json("project", "item-list", *board_args(board), "--limit", "10")\n'
        self.assertEqual(check_source(source), [])

    def test_git_list_is_not_a_gh_listing(self) -> None:
        source = 'git("worktree", "list", "--porcelain", cwd=path)\n'
        self.assertEqual(check_source(source), [])

    def test_direct_gh_negative(self) -> None:
        source = 'run([os.environ.get("TRIFORCE_GH", "gh"), "pr", "view", "1"])\n'
        breaches = check_source(source)
        self.assertTrue(any("gh() or gh_json()" in item for item in breaches))

    def test_merge_negative(self) -> None:
        source = 'git("merge", "--quiet", "origin/main", cwd=path)\n'
        breaches = check_source(source)
        self.assertTrue(any("--no-overwrite-ignore" in item for item in breaches))

    def test_merge_abort_is_exempt(self) -> None:
        source = 'git("merge", "--abort", cwd=path)\n'
        self.assertEqual(check_source(source), [])

    def test_merge_with_flag_passes(self) -> None:
        source = 'git("merge", "--no-edit", "--no-overwrite-ignore", "origin/main", cwd=path)\n'
        self.assertEqual(check_source(source), [])

    def test_rebase_negative(self) -> None:
        source = 'git("rebase", "origin/main", cwd=path)\n'
        breaches = check_source(source)
        self.assertTrue(any("rebase" in item for item in breaches))

    def test_rebase_in_a_string_is_not_flagged(self) -> None:
        source = 'message = "rebases are not used"\ngit("status", cwd=path)\n'
        self.assertEqual(check_source(source), [])

    def test_worktree_remove_negative(self) -> None:
        source = 'def cmd_start():\n    git("worktree", "remove", str(path), cwd=main)\n'
        breaches = check_source(source)
        self.assertTrue(any("worktree remove" in item for item in breaches))

    def test_unreadable_git_command_fails_closed(self) -> None:
        for source in (
            'git(command, "--quiet", "origin/main", cwd=path)\n',
            'git(command, "status", cwd=path)\n',
        ):
            breaches = check_source(source)
            self.assertTrue(breaches, source)
            self.assertTrue(any("cannot be read" in item for item in breaches), source)

    def test_list_limit_keyword_is_not_a_flag(self) -> None:
        source = 'gh("pr", "list", stdin="--limit")\n'
        breaches = check_source(source)
        self.assertTrue(any("--limit" in item for item in breaches))

    def test_merge_flag_keyword_is_not_a_flag(self) -> None:
        source = 'git("merge", "origin/main", stdin="--no-overwrite-ignore")\n'
        breaches = check_source(source)
        self.assertTrue(any("--no-overwrite-ignore" in item for item in breaches))

    def test_role_file_tool_name_negative(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            (folder / "worker.md").write_text("The Codex reviewer checks the work.\n")
            breaches = check_role_files(folder)
            self.assertTrue(breaches)
            (folder / "worker.md").write_text("The dedicated reviewer checks the work.\n")
            self.assertEqual(check_role_files(folder), [])

    def test_retired_term_negative(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "notes.md"
            path.write_text("This finding is a BLOCKER.\n")
            breaches = check_retired_terms([path], ("BLOCKER",))
            self.assertTrue(breaches)
            path.write_text("This finding is a blockage of the pipe.\n")
            self.assertEqual(check_retired_terms([path], ("BLOCKER",)), [])


if __name__ == "__main__":
    unittest.main()

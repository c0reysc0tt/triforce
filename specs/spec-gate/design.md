# Spec gate: design

## Decision flow (`scripts/check-spec-gate.py`)

For each target path:

1. Make it absolute against the hook `cwd` (or `os.getcwd()`), then `resolve()`.
2. Find the nearest existing directory at or above it and run `git -C <dir> rev-parse --show-toplevel`. Not a repository → allow.
3. If `<toplevel>/scripts/check-spec-gate.py` does not exist → allow (repository has not opted in).
4. Relative path's first part is `specs` or `docs` → allow.
5. `git -C <toplevel> symbolic-ref --short -q HEAD`; must match `^feat/(\d+)-([a-z0-9][a-z0-9-]*)$`, else block naming the branch (or "detached HEAD").
6. Check `<toplevel>/specs/<slug>/{requirements,design,tasks}.md` exist and are non-blank; block listing any that are not.

The call is allowed only if every target is allowed. Block = message on stderr, exit 2 (Claude Code and Codex treat exit 2 as a block; the OpenCode plugin throws on non-zero).

Target extraction stays as today: `file_path`, `filePath`, `path`, `notebook_path`, `notebookPath`, plus `*** Add/Update/Delete/Move` markers in `patchText`, `patch` or `command`.

Removed behaviour: the "any Markdown under specs/" check, the "outside the repository" block, and the "cwd outside this repository" block. Gating per target worktree replaces them and makes linked worktrees work.

Python 3.9 compatible, stdlib only.

## File changes

- `scripts/check-spec-gate.py`: rewrite per the flow above.
- `.claude/hooks/check-spec-gate.sh`: delete (unused; superseded).
- `.opencode/plugins/spec-gate.js`: update the fallback error text only.
- `AGENTS.md`: restate the rule to match the gate; name Codex `reviewer`; add Project Commands.
- `tests/test_check_spec_gate.py`: new, `unittest`, builds throwaway Git repositories in a temp directory.
- `docs/README.md`: update the baseline and open-work notes.

## Testing strategy

Unit tests run the script as a subprocess (as the hooks do) against temporary repositories, covering each acceptance criterion: specs/docs on `main`; code on `main`, on a non-matching branch, on detached HEAD; partial, blank and complete specs; mixed multi-path patches; paths outside any repository and in a repository without the gate; relative paths against `cwd`; malformed input; `--path` mode; a new file in a missing directory; and a linked worktree evaluated from the main checkout's script.

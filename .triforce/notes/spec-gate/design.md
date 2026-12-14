# Spec gate: design

## Decision flow (`scripts/check-spec-gate.py`)

For each target path:

1. Make it absolute against the hook `cwd` (or `os.getcwd()`), then `resolve()`.
2. Find the nearest existing directory at or above it and run `git -C <dir> rev-parse --show-toplevel`. Not a repository → allow.
3. If `<toplevel>/scripts/check-spec-gate.py` does not exist → allow (repository has not opted in).
3a. Template mode: if `<toplevel>/.triforce/TEMPLATE.md` exists, read its `template_repo:` line and compare it with the `owner/repo` parsed from `git remote get-url origin`. Equal → allow. Otherwise the repository is an uninitialised copy: continue, and append the `scripts/init-project` hint to any block message.
4. Relative path's first part is `specs` or `docs` → allow.
5. `git -C <toplevel> symbolic-ref --short -q HEAD`; must match `^feat/(\d+)-([a-z0-9][a-z0-9-]*)$`, else block naming the branch (or "detached HEAD").
6. Check `<toplevel>/specs/<slug>/{requirements,design,tasks}.md` exist and are non-blank; block listing any that are not.

The call is allowed only if every target is allowed. Block = message on stderr, exit 2 (Claude Code and Codex treat exit 2 as a block; the OpenCode plugin throws on non-zero).

Target paths come from `file_path`, `filePath`, `path`, `notebook_path`, `notebookPath`, plus `*** Add/Update/Delete/Move` markers in `patchText`, `patch` or `command`.

Python 3.9 compatible, stdlib only.

## Testing strategy

Unit tests run the script as a subprocess (as the hooks do) against temporary repositories, covering each acceptance criterion: specs/docs on `main`; code on `main`, on a non-matching branch, on detached HEAD; partial, blank and complete specs; mixed multi-path patches; paths outside any repository and in a repository without the gate; relative paths against `cwd`; malformed input; `--path` mode; a new file in a missing directory; a linked worktree evaluated from the main checkout's script; template mode across `origin` URL forms, other origins, no origin and a marker without `template_repo`; and `scripts/init-project` in a copy, in the template, with a name argument and on a second run. Tests live in `.triforce/tests/`.

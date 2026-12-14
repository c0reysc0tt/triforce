# Spec gate: requirements

## Context

The current gate (`scripts/check-spec-gate.py`) passes once any non-empty Markdown file exists under `specs/`, so after the first feature it allows every edit. It also blocks edits outside the repository (Claude memory, scratch files) and edits in linked worktrees. `AGENTS.md` describes a narrower rule (`src/`, `app/`, `lib/`) than the gate enforces and names no commands for agents to verify their work.

## User stories

- As the owner, I want agents to change code only on a feature branch whose spec is complete, so that unspecced or off-`main` work is stopped at the edit tool.
- As the planner agent, I want to write specs and docs on any branch, so that planning can happen on `main` before an issue branch exists.
- As any agent, I want a block message that says what is missing, so that I can fix the cause without guessing.
- As the owner, I want `AGENTS.md` to state the rule the gate enforces and the commands to verify work, so that agents and humans read the same rule.

## Acceptance criteria (EARS)

1. WHEN an edit targets a path under `specs/` or `docs/` at the root of a gated worktree THE SYSTEM SHALL allow it on any branch.
2. WHEN an edit targets any other path in a gated worktree AND that worktree's current branch matches `feat/<issue-number>-<slug>` AND `specs/<slug>/requirements.md`, `design.md` and `tasks.md` all exist in that worktree with non-blank content THE SYSTEM SHALL allow it.
3. WHEN an edit targets any other path in a gated worktree AND the branch does not match `feat/<issue-number>-<slug>` (including `main` and detached HEAD) THE SYSTEM SHALL block it and name the branch.
4. WHEN an edit is blocked because spec files are missing or blank THE SYSTEM SHALL name each missing or blank file.
5. WHEN an edit targets a path that is not inside a gated worktree (outside any Git repository, or in a repository without `scripts/check-spec-gate.py`) THE SYSTEM SHALL allow it.
6. WHEN one tool call names several paths THE SYSTEM SHALL allow it only if every path is allowed.
7. WHEN a target path is relative THE SYSTEM SHALL resolve it against the hook input's `cwd`, or the process working directory when there is none.
8. WHEN hook input is empty, is not JSON, or names no target path THE SYSTEM SHALL block the edit.
9. WHEN the target is in a linked Git worktree THE SYSTEM SHALL evaluate that worktree's branch and specs, not the checkout the hook script runs from.
10. THE SYSTEM SHALL accept input as Claude Code / Codex hook JSON on stdin and as `--path <paths...>` arguments (OpenCode plugin), with the same decisions.
11. `AGENTS.md` SHALL describe the rule in criteria 1–5, name the Codex `reviewer` agent for sign-off, and contain a Project Commands section listing fast checks and the full test command.

## Non-goals

- Intercepting writes made through shell commands. The gate guards edit tools only; `AGENTS.md` forbids using the shell to get around it.
- Checking that the issue number exists on GitHub (keeps the hook offline and fast).
- Size tiers or a fast path for trivial changes (separate spec).
- Automating handoffs, the Kanban board, or CI (separate spec).

## Edge cases

- New file in a directory that does not exist yet: resolve the repository from the nearest existing parent.
- Symlinks: resolve before deciding, so `.claude/skills/spec-workflow/...` is judged by its real path under `.agents/`.
- Spec slug containing characters outside `[a-z0-9-]`: branch does not match; blocked.
- `git` unavailable or failing on a path inside a repository: block (fail closed).

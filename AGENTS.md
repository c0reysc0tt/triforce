# Project Engineering & Spec Workflow Rules

> If `.triforce/TEMPLATE.md` exists, read it first: it says how these rules apply to the repository you are in.

## Core Lifecycle
1. **No Unspecced Code:** You may edit `specs/` and `docs/` on any branch. Any other file in the repository (code, tests, config, scripts, and this file) may change only on a `feat/<issue-number>-<slug>` branch whose `specs/<slug>/` contains non-blank `requirements.md`, `design.md`, and `tasks.md`. Files outside the repository are not covered.
2. **GitHub Issues as Source of Truth:** Every approved feature or task must be tracked via a GitHub Issue using the `gh` CLI (`gh issue create`, `gh issue view`, `gh issue edit`). The `<issue-number>` in the branch name is that issue; `<slug>` is the spec folder name (lowercase letters, digits, hyphens).
3. **Git Worktree Hygiene:** Implementation work happens in isolated feature branches/worktrees (`feat/<issue-number>-<slug>`), never directly on `main`.
4. **Adversarial Sign-Off:** No PR or branch may be merged until the Codex `reviewer` agent (`.codex/agents/reviewer.toml`) has reviewed it against `requirements.md` and `design.md`.

## Spec Gate
`scripts/check-spec-gate.py` enforces rule 1 on the edit tools of Claude Code (`.claude/settings.json`), Codex (`.codex/hooks.json`), and OpenCode (`.opencode/plugins/spec-gate.js`). It judges each file by the worktree that contains it, so linked worktrees work. It does not see shell commands: never use the shell (`cat >`, `sed -i`, scripts) to write files the gate would block. When it blocks you, its message names the branch or the missing spec files; fix that cause.

## Project Commands
Run the fast checks before every commit. The full suite must pass before opening a PR. Fill these in for the project; keep the headings so agents can find them. When a command is not set, say so in the PR instead of guessing one.

| Purpose | Command |
| --- | --- |
| Install / setup | _not set_ |
| Format check | _not set_ |
| Lint (fast) | _not set_ |
| Unit tests (fast) | _not set_ |
| Full test suite | _not set_ |
| Build / run | _not set_ |

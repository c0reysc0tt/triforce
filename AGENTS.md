# Project Engineering & Spec Workflow Rules

## Core Lifecycle
1. **No Unspecced Code:** Never write or modify application source code (`src/`, `app/`, `lib/`) unless a corresponding feature folder exists in `specs/<feature-slug>/` containing `requirements.md`, `design.md`, and `tasks.md`.
2. **GitHub Issues as Source of Truth:** Every approved feature or task must be tracked via a GitHub Issue using the `gh` CLI (`gh issue create`, `gh issue view`, `gh issue edit`).
3. **Git Worktree Hygiene:** Implementation work happens in isolated feature branches/worktrees (`feat/<issue-number>-<slug>`), never directly on `main`.
4. **Adversarial Sign-Off:** No PR or branch may be merged until reviewed by the Adversarial Reviewer agent against `requirements.md` and `design.md`.

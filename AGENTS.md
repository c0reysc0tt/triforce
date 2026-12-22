# Project Engineering & Spec Workflow Rules

> If `.triforce/TEMPLATE.md` exists, read it first: it says how these rules apply to the repository you are in.

## Core Lifecycle
1. **No Unspecced Code:** You may edit `specs/` and `docs/` on any branch. Any other file in the repository (code, tests, config, scripts, and this file) may change only on a `feat/<issue-number>-<slug>` branch whose `specs/<slug>/` contains non-blank `requirements.md`, `design.md`, and `tasks.md`. Files outside the repository are not covered. The one exception is a template upgrade: the Owner runs `scripts/triforce upgrade`, which changes the template's shared files on a `triforce/upgrade-<sha>` branch and opens a pull request.
2. **GitHub Issues as Source of Truth:** Every approved feature or task must be tracked via a GitHub Issue using the `gh` CLI (`gh issue create`, `gh issue view`, `gh issue edit`). The `<issue-number>` in the branch name is that issue; `<slug>` is the spec folder name (lowercase letters, digits, hyphens).
3. **Git Worktree Hygiene:** Implementation work happens in isolated feature branches/worktrees (`feat/<issue-number>-<slug>`), never directly on `main`.
4. **Adversarial Sign-Off:** No PR or branch may be merged until the Reviewer has reviewed it against `requirements.md` and `design.md` (a template upgrade, which has no spec, against the project's own edits to the files it changes).

## Roles
Each role runs on its own AI tool and subscription, so the work is spread across providers and the Reviewer is never the model that wrote the code.

- **Owner (human):** approves specs, may write any spec, code or test at any stage, and decides what merges.
- **Planner:** writes specs with the Owner and tracks approved work in GitHub issues. Edits only `specs/` and `docs/`.
- **Worker:** implements one issue at a time on its feature branch and opens the pull request.
- **Reviewer:** reviews pull requests against the issue and its spec. Does not change code, merge, or close issues.

## Tool Bindings
At the start of a session, find your tool in this table: its row is your role, unless the Owner assigns you another. Read the role profile and follow it, whether or not your tool loaded it for you. If your tool is not listed, ask the Owner which role you have. To give a role to a different tool, change its row and give the new tool a profile and a spec gate hook in its own format.

| Role | Tool | Role profile | Spec gate hook |
| --- | --- | --- | --- |
| Planner | Claude Code | `.claude/agents/tpo.md` | `.claude/settings.json` |
| Worker | OpenCode | `.opencode/agents/worker.md` | `.opencode/plugins/spec-gate.js` |
| Reviewer | Codex | `.codex/agents/reviewer.toml` | `.codex/hooks.json` |

## Spec Gate
`scripts/check-spec-gate.py` enforces rule 1 on the edit tools of every tool in Tool Bindings, through the hook named in its row. A hook passes the edit as hook JSON on stdin (`tool_input.file_path` or a patch, and `cwd`) or as `--path <files>`; exit code 2 means blocked. It judges each file by the worktree that contains it, so linked worktrees work. It does not see shell commands: never use the shell (`cat >`, `sed -i`, scripts) to write files the gate would block. When it blocks you, its message names the branch or the missing spec files; fix that cause.

## Workflow
Every handoff is an issue number, a PR number, a board status, a label or a comment on GitHub. Never ask the Owner to carry text between agents. Workflow steps go through `scripts/triforce` (run it with no arguments for usage); the board it uses is set in `triforce.json`.

| Step | Who | How |
| --- | --- | --- |
| Spec | Planner with Owner | `specs/<slug>/` with numbered criteria (`R1`, `R2`, …), approved phase by phase, pushed to the default branch |
| Track | Planner | One issue per PR-sized slice, then `scripts/triforce status <n> Ready` |
| Pick | Worker | `scripts/triforce next` (the first Ready, unblocked issue in board order: the Owner sets priority by dragging cards), then `scripts/triforce start <n>`, which claims the issue and creates its worktree at `../<repo>.worktrees/feat/<n>-<slug>` |
| Build | Worker | Implement in that worktree; `scripts/triforce check fast` before each commit |
| Open | Worker | Push, open a PR that closes the issue and checks off its criteria, `scripts/triforce status <n> "In Review"`, then `scripts/triforce ci <pr>` |
| Review | Reviewer | `scripts/triforce review <pr> --verdict approve\|changes --sha <head> --body-file …` |
| Revise | Worker, on request | `scripts/triforce start <n>` for the worktree (the issue stays In Review; spec fixes on the default branch are merged in), read the PR's review comments, fix or reply, push, wait for CI |
| Merge | Owner | Merges when the PR has `review-approved` and green CI; the board moves the issue to Done, and the next `start` removes the merged worktree unless it holds local changes, commits or ignored files (`scripts/triforce clean`, run by the Owner, handles those) |
| Upgrade | Owner | `scripts/triforce upgrade` opens a PR with the template's latest shared files, or adds a commit to the one already open; reviewed and merged like any other |

Collaboration rules:
- **The board status is the claim.** Agents take only Ready issues. An issue In Progress belongs to whoever moved it there, including the Owner. Once its PR is open, an issue stays In Review through revisions until the merge; the review labels say whether it awaits changes or approval.
- **One writer per worktree at a time.** Before resuming a branch, run `scripts/triforce start <n>` again: it fetches and merges commits others pushed to the branch and new commits from the default branch, never over uncommitted changes or ignored files.
- **New commits need a new review.** `review-approved` covers only the head the Reviewer named; CI removes the label when new commits arrive.
- **Criteria change in the spec first.** Changing what an issue must do means changing `requirements.md` (and the issue) in the same change.

## Project Commands
`scripts/triforce check fast` runs Format check, Lint (fast) and Unit tests (fast) and is required before every commit. CI runs `check setup` and `check full` on every pull request, so agents do not run the full suite themselves. A new project fills these in through its first spec (see the Planner profile); keep the Purpose names so the script finds them, and wrap each command in backticks. A command left `_not set_` is skipped and reported; say so in the PR.

| Purpose | Command |
| --- | --- |
| Install / setup | _not set_ |
| Format check | _not set_ |
| Lint (fast) | _not set_ |
| Unit tests (fast) | _not set_ |
| Full test suite | _not set_ |
| Build / run | _not set_ |

## Project Rules
This section holds rules specific to this project. `scripts/triforce upgrade` keeps it as it is. Examples: safety limits on what agents may do; how claims must be evidenced; sources of truth in priority order (for example issues, then specs, then docs); archive folders agents read only when an issue names a file there.

_None yet._

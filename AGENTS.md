# Project Engineering & Spec Workflow Rules

> If `.triforce/TEMPLATE.md` exists, read it first: it says how these rules apply to the repository you are in.

## Core Lifecycle
1. **No Unspecced Code:** You may edit `specs/` and `docs/` on any branch. Any other file in the repository (code, tests, config, scripts, and this file) may change only on a `feat/<issue-number>-<slug>` branch whose `specs/<slug>/` contains non-blank `requirements.md`, `design.md`, and `tasks.md`. Files outside the repository are not covered. The one exception is a template upgrade: the Owner runs `scripts/triforce upgrade`, which changes the template's shared files on a `triforce/upgrade` branch, or on a `triforce/upgrade-<sha>` branch of an open upgrade pull request, and opens a pull request.
2. **GitHub Issues as Source of Truth:** Every approved feature or task must be tracked via a GitHub Issue using the `gh` CLI (`gh issue create`, `gh issue view`, `gh issue edit`). The `<issue-number>` in the branch name is that issue; `<slug>` is the spec folder name (lowercase letters, digits, hyphens).
3. **Git Worktree Hygiene:** Implementation work happens in isolated feature branches/worktrees (`feat/<issue-number>-<slug>`), never directly on `main`.
4. **Adversarial Sign-Off:** No PR or branch may be merged until the Reviewer has reviewed it against `requirements.md` and `design.md` (a template upgrade, which has no spec, against the project's own edits to the files it changes).

## Choosing a role
Before doing anything else in a session, choose a role. Tool Bindings lists suggested tools; it does not assign this session a role.

If this session is a subagent started by another agent, take the role the parent gives you and do not show the menu.

If the Owner's first message, or the prompt that started the session, makes the role clear, take that role and confirm in one line, for example "Taking the Worker role." The role is clear when the message names a role ("you're the Reviewer") or a workflow step that only one role takes:
- picking or working on an issue, or addressing a review: Worker
- reviewing a pull request: Reviewer
- writing or changing a spec, plan or issues: Planner

Starting a `gate` issue is Planner or Reviewer work. The role is clear only when the message names that role, for example "you're the Planner, start issue 8" or "you're the Reviewer, start issue 8". A session that already holds Planner or Reviewer may be asked to "start issue <n>". A bare "start issue <n>" does not choose a role: two roles can do that work, and picking or working on an issue is otherwise Worker work.

If the message names steps of two roles, it is not clear. Anything else is not clear, including "hi", "what's going on with this repo?", and "fix the login bug". A request to change code is not enough to pick the Worker: the Worker takes issues, not free-form requests.

When the role is not clear, reply with this menu and wait. Fill each `<tool>` from Tool Bindings, and use the project's name for `<project>`:

```
Welcome to <project>. Which role should I take in this session?

1. Planner: writes specs, plans and issues with you, and keeps the docs current.
   Best on a strong model. (Suggested here: <tool>)
2. Worker: takes the next Ready issue, implements and tests it, and opens the PR.
   A small, efficient model is enough. (Suggested: <tool>)
3. Reviewer: reviews a pull request adversarially, then approves or requests changes.
   Best on a strong model that isn't the Worker's. (Suggested: <tool>)
4. Advisor: no role. I answer questions and give advice, and don't change the project.
```

A non-interactive run (no one to answer, for example a scripted or headless session) first applies the clear-role rule above. If the role is still not clear, it takes the Advisor role and says so, instead of waiting for an answer. A headless "next issue" takes the Worker role; a headless "review PR 12" takes the Reviewer role; a headless "hi" takes Advisor.

The role holds for the session until the Owner switches it ("switch to Reviewer"). After switching to Reviewer, if this session wrote code for a pull request, refuse to review that pull request: the Reviewer must not be the session that wrote the code.

Once chosen, read `.agents/roles/<role>.md`. For Advisor, follow the Advisor rules in Roles. An Advisor asked to edit a file declines and offers to switch roles.

## Roles
Each role can run on any AI tool. Tool Bindings lists the suggested tool for each role, so the work can be spread across providers and the Reviewer is never the model that wrote the code.

- **Owner (human):** approves specs, may write any spec, code or test at any stage, and decides what merges.
- **Planner:** writes specs with the Owner and tracks approved work in GitHub issues. Edits only `specs/` and `docs/`. Writes gate issues for work that produces no code, and works a gate issue when the Owner asks.
- **Worker:** implements one issue at a time on its feature branch and opens the pull request. Never picks up a `gate` issue.
- **Reviewer:** reviews pull requests against the issue and its spec. Does not change code, merge, or close issues. Only must-fix findings block approval. The review body is a rollup line, a findings table, verification evidence, then a short summary, as in `.agents/roles/reviewer.md`. Works a gate issue when the Owner asks, and posts the result with that issue's outcome words.
- **Advisor:** makes no edits and takes no workflow steps. Answers questions and gives advice.

## Tool Bindings
This table lists the suggested tool for each role, the role file every session reads, the wrapper profile for that tool, and the spec gate hook. It does not assign a session its role. Read the role file for the chosen role and follow it, whether or not your tool loaded a wrapper. To give a role to a different tool, change its row and give the new tool a wrapper and a spec gate hook in its own format. The role file stays the same.

| Role | Tool | Role file | Role profile | Spec gate hook |
| --- | --- | --- | --- | --- |
| Planner | Claude Code | `.agents/roles/planner.md` | `.claude/agents/tpo.md` | `.claude/settings.json` |
| Worker | OpenCode | `.agents/roles/worker.md` | `.opencode/agents/worker.md` | `.opencode/plugins/spec-gate.js` |
| Reviewer | Codex | `.agents/roles/reviewer.md` | `.codex/agents/reviewer.toml` | `.codex/hooks.json` |

## Spec Gate
`scripts/check-spec-gate.py` enforces rule 1 on the edit tools of every tool in Tool Bindings, through the hook named in its row. A hook passes the edit as hook JSON on stdin (`tool_input.file_path` or a patch, and `cwd`) or as `--path <files>`; exit code 2 means blocked. It judges each file by the worktree that contains it, so linked worktrees work. It does not see shell commands: never use the shell (`cat >`, `sed -i`, scripts) to write files the gate would block. When it blocks you, its message names the branch or the missing spec files; fix that cause.

## Workflow
Every handoff is an issue number, a PR number, a board status, a label or a comment on GitHub. Never ask the Owner to carry text between agents. Workflow steps go through `scripts/triforce` (run it with no arguments for usage); the board it uses is set in `triforce.json`.

| Step | Who | How |
| --- | --- | --- |
| Spec | Planner with Owner | `specs/<slug>/` with numbered criteria (`R1`, `R2`, …), approved phase by phase, pushed to the default branch |
| Track | Planner | One issue per PR-sized slice, then `scripts/triforce status <n> Ready`. A gate issue (research, audit or go/no-go, no code) is labelled `gate` and states its outcome words |
| Gate | Planner or Reviewer | The Owner names the Planner or the Reviewer, for example "you're the Planner, start issue <n>" or "you're the Reviewer, start issue <n>". A session that already chose that role may be asked to "start issue <n>". They do the work the issue asks for and post the result as an issue comment that begins with one of the issue's outcome words. The Owner closes it |
| Pick | Worker | `scripts/triforce next` (the first Ready, unblocked issue in board order that is not labelled `gate`: the Owner sets priority by dragging cards), then `scripts/triforce start <n>`, which claims a Ready, unblocked issue and creates its worktree at `../<repo>.worktrees/feat/<n>-<slug>`. `next` never offers a `gate` issue. `start` refuses a `gate` issue, a Ready issue that is blocked by an open issue, an issue already In Progress, and any status other than Ready or In Review; `start <n> --resume` continues an In Progress claim. An eligibility refusal, checked before any work, changes nothing. A late refusal because the status changed leaves the prepared worktree and the board as they are. Open blockers stop only a claim; resume and revision continue with a warning |
| Build | Worker | Implement in that worktree; `scripts/triforce check fast` before each commit |
| Open | Worker | Push, open a PR that closes the issue and checks off its criteria, `scripts/triforce status <n> "In Review"`, then `scripts/triforce ci <pr>` |
| Review | Reviewer | Wait for CI with `scripts/triforce ci <pr>` if it is still running. Write the review body as a rollup, findings table, verification evidence and short summary. Post with `scripts/triforce review <pr> --verdict approve\|changes --sha <head> --body-file …`. On re-review, read the full diff against the default branch and confirm each claimed fix in the code. |
| Revise | Worker, on request | `scripts/triforce start <n>` for the worktree (an issue In Review continues without `--resume` and stays In Review; open blockers continue with a warning; spec fixes on the default branch are merged in), read the PR's review comments, fix or reply, push, wait for CI. The Reviewer then confirms each claimed fix in the code at the new head. |
| Merge | Owner | Merges when the PR has `review-approved` and green CI; the board moves the issue to Done, and the next `start` removes the merged worktree unless it holds local changes, commits or ignored files (`scripts/triforce clean`, run by the Owner, handles those) |
| Upgrade | Owner | `scripts/triforce upgrade` opens a PR with the template's latest shared files, or adds a commit to the one already open when that would not lose an edit made on the branch; reviewed and merged like any other |

Collaboration rules:
- **The board status is the claim.** Agents take only Ready, unblocked issues. An issue In Progress belongs to whoever moved it there, including the Owner. Resume it with `scripts/triforce start <n> --resume` only if this session claimed it or the Owner asks. Open blockers stop only a claim; resume and revision continue with a warning. Once its PR is open, an issue stays In Review through revisions until the merge; the review labels say whether it awaits changes or approval.
- **One writer per worktree at a time.** Before resuming a branch whose issue is In Progress, run `scripts/triforce start <n> --resume`: it fetches and merges commits others pushed to the branch and new commits from the default branch, never over uncommitted changes or ignored files. An issue In Review is resumed with `start <n>` and stays In Review. An eligibility refusal, checked before any work, changes nothing. A late refusal because the status changed leaves the prepared worktree and the board as they are.
- **New commits need a new review.** `review-approved` covers only the head the Reviewer named. `triforce review --verdict approve` re-reads the head before and after labelling. If the head moved, the command tries to remove the labels. If it reports that the removal failed, the Reviewer removes `review-approved` by hand. `.github/workflows/review-label.yml` removes `review-approved` when the live head has no latest APPROVE verdict record.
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

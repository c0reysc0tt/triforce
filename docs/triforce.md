# The Triforce workflow

Triforce is a spec-driven, Agile-style workflow for one developer and three AI agents. Each session chooses a role; GitHub issues, pull requests, comments and CI carry every handoff, and you decide what merges. Claude Code, OpenCode and Codex are the default suggested tools.

## Roles

| Role | Does | Default suggested tool |
| --- | --- | --- |
| Owner (you) | Approves specs, can do any step yourself, merges | — |
| Planner | Writes specs with you; turns approved work into GitHub issues | Claude Code |
| Worker | Implements one issue on its feature branch; opens the pull request | OpenCode |
| Reviewer | Reviews pull requests against the issue and spec | Codex |
| Advisor | Answers questions and gives advice; makes no edits and takes no workflow steps | — |

Role instructions live in `.agents/roles/planner.md`, `.agents/roles/worker.md` and `.agents/roles/reviewer.md`. Those files name no tool, so any tool can follow them. The existing profiles (`.claude/agents/tpo.md`, `.opencode/agents/worker.md`, `.codex/agents/reviewer.toml`) are thin wrappers: they keep each tool's header or settings and point at the matching role file.

The Tool Bindings table in [AGENTS.md](../AGENTS.md) lists the suggested tool for each role, the role file, the wrapper, and how the spec gate is wired. It does not assign a session its role.

## Choosing a role

At the start of a session, the agent chooses a role before doing anything else:

- If the first message or its context makes the role clear ("next issue", "work on #12", "review PR 12", "help me write a spec", "you're the Planner, start issue 12"), it takes that role and confirms in one line ("Taking the Worker role.").
- A bare "start issue 12" does not choose a role: name the Planner or the Reviewer, or use a session that already chose that role.
- Otherwise it shows the role menu in `AGENTS.md` and waits. Suggestions in the menu come from Tool Bindings.
- A subagent takes the role its parent gives it and never shows the menu.
- A non-interactive run first applies the clear-role rule. If the role is still not clear, it takes Advisor and says so. A headless "next issue" takes Worker; a headless "review PR 12" takes Reviewer; a headless "hi" takes Advisor.
- The role holds for the session until you switch it ("switch to Reviewer").

Claude Code and Codex add a session-start reminder to choose a role, as a backup for models that skip the instruction.

## Setup

You need `git`, `gh` signed in with board access (`gh auth login`, then `gh auth refresh -s project`), `python3` 3.9 or later for the spec gate and `scripts/triforce`, and the tool for each role, signed in with its own account. For the defaults:

- Claude Code: [authentication](https://code.claude.com/docs/en/authentication)
- OpenCode: [Go setup](https://opencode.ai/docs/console/go/#how-it-works)
- Codex: [authentication](https://developers.openai.com/codex/auth)

Keep tokens and API keys out of the repository, issues and pull requests.

`scripts/init-project` sets up the board: one GitHub Project named Triforce on your account, shared by all your projects, with the statuses Ready, In Progress, In Review and Done. It links the repository, creates the `review-approved`, `review-changes` and `gate` labels, and records the board in `triforce.json`. Run `python3 scripts/triforce setup-board` to do this again later. If the `gate` label already exists, `setup-board` leaves its colour and description as they are. GitHub moves an issue to Done when it closes through the board's "Item closed" workflow, which a board created by a script starts with switched off: turn it on once in the board's Workflows settings (`setup-board` prints the link when it is off).

A committed `.githooks/pre-commit` runs `scripts/triforce check fast` from the repository root, so a commit fails when those checks fail. With every fast Project Command still `_not set_`, the hook passes and reports the skipped commands. `init-project` sets `core.hooksPath` to `.githooks`. In a fresh clone, run `python3 scripts/triforce check setup` once: it sets `core.hooksPath` when that value is unset, and when another hooks path is already set (including a global one) it leaves that value and warns. There is no pre-push hook; CI runs the full suite.

Open each tool however you like (terminal tabs, a multiplexer, an editor extension) in the project or one of its worktrees. Each tool reads `AGENTS.md` and chooses a role as described in Choosing a role.

## Using a different tool for a role

1. Change the role's suggested tool in Tool Bindings in `AGENTS.md`. The role file does not change.
2. Give the new tool a thin wrapper in its own format that points at the role file; the existing wrappers are the reference.
3. Wire the spec gate into the tool's file-editing hook: call `python3 scripts/check-spec-gate.py` with the hook's JSON on stdin (`tool_input` with `file_path` or a patch, and `cwd`) or with `--path <files>`. Exit code 2 means the edit is blocked.
4. Make sure the tool reads `AGENTS.md`, or point its own instruction file at it.

## Workflow

Everything an agent needs is on GitHub, so each step starts from a short instruction and a number. You never copy text between tools.

1. **Spec.** You and the Planner write `specs/<slug>/`: requirements with numbered criteria (`R1`, `R2`, …), then the design, then tasks, with your approval after each. Edge cases that define behaviour cite or become numbered criteria, so the spec cannot contradict itself. The Planner pushes the approved spec to the default branch. A new project's first spec also fills in the Project Commands and CI toolchain setup.
2. **Issues.** The Planner splits the tasks into pull-request-sized issues. Each names the spec, the criteria it implements, its tasks and any `Blocked by #n`, and lands in Ready on the board. Work that produces no code is a gate issue: the Planner labels it `gate` and states the question, the evidence required and the outcome words (for example `CERTIFIED` / `NOT CERTIFIED`).
3. **Build.** Tell the Worker "next issue" (or "work on #12"). It takes the first Ready issue on the board whose blockers are closed and that is not labelled `gate` (drag cards in the Ready column to set the order; new issues land at the bottom), moves it to In Progress, and works in its own worktree at `../<repo>.worktrees/feat/<issue>-<slug>`. It runs the fast checks before each commit, works through the self-checks in [review-lessons.md](review-lessons.md), then opens a pull request that closes the issue and says how each criterion is met. The issue moves to In Review. The Worker waits for CI and fixes failures; after two failed attempts it comments on the pull request and stops. `next` never offers a `gate` issue. `start` claims only a Ready, unblocked issue; it refuses a `gate` issue, an issue it is blocked by, an issue already In Progress, and any other status. An eligibility refusal, checked before any work, changes nothing. A late refusal because the status changed leaves the prepared worktree and the board as they are. Open blockers stop only a claim; resume and revision continue with a warning. Resume an In Progress claim with `start <n> --resume` only if that session claimed it or you ask. An issue In Review continues with `start <n>` and stays In Review.
4. **Gate.** Name the Planner or the Reviewer and ask that session to start the gate issue, for example "you're the Planner, start issue 12" or "you're the Reviewer, start issue 12". A session that already chose that role can be told "start issue 12". They do the work the issue asks for and post the result as an issue comment that begins with one of the issue's outcome words. PR verdicts (`approve` / `changes`) apply only to pull requests. You close the gate issue.
5. **Review.** Tell the Reviewer "review PR 34". It checks the issue's criteria and scope, the whole spec, and general code quality. If CI is still running, it waits with `scripts/triforce ci`. The review body is a rollup such as `1 must-fix · 2 should-fix · 0 nice-to-fix`, a findings table (severity, file, lines, finding, required fix), verification evidence, then a short summary. A finding is marked `pattern` when it is a repeatable kind of mistake. Only must-fix findings block approval; with only should-fix or nice-to-fix findings and green CI, it approves and lists the should-fix findings for you. It posts one review with inline comments that start with the severity, and a final `Verdict: APPROVE` or `Verdict: CHANGES REQUESTED` naming the commit it reviewed. It also sets `review-approved` or `review-changes`. An approval re-reads the head before and after labelling. If the head moved, the command tries to remove the labels and the Reviewer reviews the new commits. If it reports that the removal failed, the Reviewer removes `review-approved` by hand. To confirm a suspected finding it may use a temporary worktree outside the repository; it never commits or pushes from there.
6. **Revise.** Resolve comments yourself, or tell the Worker "address the review on PR 34". The Worker fixes the findings on the same pull request and replies on each comment. On re-review the Reviewer reads the full diff against the default branch, confirms each claimed fix in the code rather than from the Worker's summary, and resolves the comments it agrees are addressed. If you dispute a finding, the Reviewer answers the argument and either resolves the thread or leaves it open and says why; you decide. When the must-fix findings are fixed and CI passes, it approves without adding new scope. The issue stays In Review while it is revised, so `start <n>` continues without `--resume`. Open blockers continue with a warning. If a finding needs a spec change, you and the Planner make it on the default branch, and `start` merges it into the feature branch. A new commit leaves `review-approved` only when the live head still has a latest APPROVE verdict record; otherwise the review-label workflow removes it, so ask the Reviewer to review again.
7. **Merge.** You merge when the pull request is `review-approved` with green CI. The issue closes and moves to Done. The next `start` removes the merged branch's worktree (feature or upgrade) if it holds nothing Git lacks: no local changes or commits and no ignored files. Run `scripts/triforce clean` to see merged worktrees that hold ignored files (such as `.env` or `node_modules`), and `clean --yes` to remove them.

You can step in anywhere: write a spec, take an issue (drag it to In Progress so the Worker leaves it alone), push commits to a branch, or review a pull request yourself. Agents work from the branch and board as they find them. Two rules keep this smooth: one writer per worktree at a time, and when you change what an issue must do, change the spec too.

CI (`.github/workflows/ci.yml`) runs the Project Commands from `AGENTS.md` on every pull request: setup, then format, lint and the full test suite. Heavy tests belong there, not in an agent session. Add your language's toolchain setup to that workflow.

### Commands

`scripts/triforce` holds every workflow step, for you and for the agents:

| Command | Does |
| --- | --- |
| `next` | Prints the next Ready issue that can start; skips issues labelled `gate` |
| `start <n> [--resume]` | Claims a Ready, unblocked issue `n`: worktree, merge pushed commits and the default branch (never over uncommitted changes or ignored files), In Progress. An issue In Review continues and stays there. An issue In Progress continues only with `--resume`, and its status is not written. Any other status is refused until it is set to Ready. Removes merged worktrees without ignored files. Refuses a `gate` issue. An eligibility refusal, checked before any work, changes nothing. A late refusal because the status changed leaves the prepared worktree and the board as they are. Open blockers stop only a claim; resume and revision continue with a warning |
| `status <n> <status>` | Sets the board status (Ready, In Progress, In Review, Done) |
| `check fast\|full\|setup` | Runs a set of Project Commands; `setup` also turns on `.githooks` when `core.hooksPath` is unset |
| `ci <pr>` | Waits for a pull request's CI checks |
| `review <pr> …` | Posts the Reviewer's review and verdict label |
| `setup-board` | Finds or creates the board, links the repository, creates labels (`review-approved`, `review-changes`, `gate`) |
| `clean [--yes]` | Lists merged worktrees and their ignored files; `--yes` removes them (you run it, not the agents) |
| `upgrade` | Opens a pull request bringing in the template's latest shared files (you run it, not the agents) |

### Template updates

Project-specific rules belong in the `## Project Rules` section of [AGENTS.md](../AGENTS.md), after Project Commands. Put safety limits, evidence rules, sources of truth and similar project constraints there.

`init-project` records the template in `triforce.json`. Run `python3 scripts/triforce upgrade` to open a pull request on a `triforce/upgrade` branch with the template's current scripts, role files, role wrappers, skill, hooks, gate, review-label workflow, `.githooks/` and this guide. When the project has no `docs/review-lessons.md`, upgrade creates it from the template starter and leaves an existing copy unchanged. After merging an upgrade that adds the pre-commit hook, run `python3 scripts/triforce check setup` once in your clone. `AGENTS.md` takes the template's text but keeps your Tool Bindings and Project Commands tables and your Project Rules section. A kept table whose header matches the template's stays as it is. When the header differs, the table is rebuilt with the template's columns: your values stay where that column exists, the template fills columns you lack, and extra rows of yours follow the template's rows. `.github/workflows/ci.yml` is never overwritten; the pull request links the template's version when it differs. Files the template stopped shipping are left in place. Have the Reviewer check the pull request for project-specific edits it would lose, then merge it. There is one upgrade pull request at a time, on `triforce/upgrade`, or on a `triforce/upgrade-<sha>` branch when that is the open pull request. A pull request from a fork is ignored.

Running `upgrade` while that pull request is open can add the template's newer files as another commit, so the pull request is revised like any other: the Reviewer re-reviews it and resolves its own comments. That run needs a clean worktree whose `HEAD` equals `origin/<branch>`. If `HEAD` is ahead, push; if it is behind, fast-forward with `git merge --ff-only --no-overwrite-ignore origin/<branch>`; if the two have diverged, reconcile by hand. Upgrade does not run those commands. It then compares each template-owned file, and `AGENTS.md`, in the old template, the new template and the branch. The old template is the commit named by the newest upgrade commit on the branch, read from the template repository. A renamed or moved template is allowed when that commit still resolves in the clone; only a missing SHA is refused. A file the branch already matches in the new template is left alone. A file the branch still matches in the old template is replaced with the new template. An edit made on the branch is kept when that template file did not change, including a deletion, and is listed under "Kept edits made on this branch" when it differs from the new template. The write set is the exact list of paths this run will write: files classified as write, `AGENTS.md` when it is written, `triforce.json` when its `template` value changes or the file is missing, and each create-only file absent from the tree at `HEAD`. Destination checks, link checks, folder checks, ignored-file checks and staging with `git --literal-pathspecs` cover only that write set, and they all run before the first write. When both the branch and the template changed the same file, upgrade stops, writes nothing, and prints commands for finishing by hand. Those commands fetch the old and new template SHAs and apply a literal path list of the new template's files, plus `AGENTS.md` if it ships one, whose old and new entries differ, whose `HEAD` entry does not already equal new, and which are not deleted at `HEAD`. Files the new template no longer ships are left alone. A deleted file that the new template still ships and changed is restored only by a commented checkout command, so running the printed steps keeps the deletion. When the path list is empty, the diff line is omitted. The manual commit uses `--allow-empty`, so the new template is recorded even when a deletion is kept. `AGENTS.md` is merged with the branch's copy only when the branch's edits are all in the kept tables and the Project Rules section; an edit outside those parts is kept if the template's `AGENTS.md` did not change, and is a conflict otherwise. When nothing needs committing but files are kept, the pull request body is still updated with that list, even when the branch no longer differs from the default branch. While a pull request is open, upgrade never removes the worktree or the local branch.

Without an open pull request, commits upgrade did not make are refused: open a pull request for the branch, or reopen its closed one, and run upgrade again, or delete the branch if it is no longer needed. If the branch has only upgrade commits, or none, an unfinished upgrade continues. If `upgrade` fails before the pull request opens, running it again continues the same branch. It never discards, resets, force-pushes or overwrites an edit made on the branch: if the branch holds uncommitted or untracked files, ignored files where it would write, or `triforce.json` that is not valid JSON or not valid UTF-8, it stops and says how to finish. A missing `triforce.json` is created with the template value, on a first upgrade and on an existing branch.

A project created before `upgrade` existed can run the template's copy once: `python3 <template checkout>/scripts/triforce upgrade --from <owner>/<template repo>` from the project folder. The upgrade records the template in `triforce.json`, so later runs need no `--from`.

The spec gate keeps code changes on feature branches with complete specs. See [AGENTS.md](../AGENTS.md) for the rules every agent follows and [README.md](README.md) in this folder for agent-maintained project context.

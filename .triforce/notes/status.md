# Template status

What the template does, what has been verified, and what is left. Design notes: [spec-gate/](spec-gate/) and [agent-workflow.md](agent-workflow.md).

## Baseline

- **Template mode.** `.triforce/TEMPLATE.md` marks this repository as the template source; the spec gate allows every edit while it exists and `origin` is `c0reysc0tt/triforce`. `scripts/init-project` turns a copy into a project: it refuses to run in the template, deletes `.triforce/`, writes a starter `README.md`, runs `triforce setup-board` (a failure there is reported, not fatal) and lists the manual steps. A copy that has not been initialised is gated, and the gate's messages point to `init-project`.
- **Spec gate.** `scripts/check-spec-gate.py` allows `specs/` and `docs/` on any branch, and other repository files only on `feat/<issue>-<slug>` with non-blank `specs/<slug>/{requirements,design,tasks}.md`. It judges each file by its own worktree and ignores paths outside gated repositories. Every bound tool's hook shares it. It does not see shell writes; `AGENTS.md` forbids them as a bypass.
- **Roles and tool bindings.** `AGENTS.md` defines the Owner, Planner, Worker and Reviewer roles and binds each agent role to a tool with its role profile and spec gate hook. Each agent finds its own row at session start. Shipped docs refer to roles.
- **Workflow.** `AGENTS.md` (Workflow, collaboration rules) and `docs/triforce.md` describe it; `scripts/triforce` implements every step: `next`, `start`, `status`, `check`, `ci`, `review`, `setup-board`. The board is one personal GitHub Project (Ready, In Progress, In Review, Done) recorded in `triforce.json`. Worktrees live at `../<repo>.worktrees/feat/<n>-<slug>`. The Reviewer posts a COMMENT review with a verdict line and reviewed head, and sets `review-approved` or `review-changes`; `.github/workflows/review-label.yml` removes `review-approved` on new commits. `.github/workflows/ci.yml` runs Project Commands (`check setup`, `check full`) and, in the template only, the template checks.
- **Role profiles.** Planner (`.claude/agents/tpo.md`, with the spec workflow skill): numbered criteria, pushes the approved spec, writes PR-sized issues in a fixed format, sets them Ready. Worker (`.opencode/agents/worker.md`): next/start, fast checks, PR with criteria checklist, In Review, CI wait with a two-attempt cap, addressing reviews. Reviewer (`.codex/agents/reviewer.toml`, sandbox settings in `.codex/config.toml`): three-part review, posts through `triforce review`.

## Verified

- Template checks in `TEMPLATE.md`: 83 tests. `scripts/triforce` is tested against real Git repositories (bare origin, worktrees, rebase onto pushed commits) and a fake `gh` (`.triforce/tests/fake_gh.py`).
- CI on the template's `main` passes, template checks included.
- Live trial (`c0reysc0tt/triforce-trial`, 2026-12-14): `gh repo create --template`; the gate blocking an uninitialised copy with the `init-project` hint; `init-project` creating board #1 "Triforce" with Ready / In Progress / In Review / Done through the `updateProjectV2Field` mutation, linking the repository and creating both labels; `triforce status` adding issues to the board; `project item-list` JSON matching what `next` reads (`status`, `content.type`, `content.number`, `content.url`); `next` choosing #1; `gh pr checks` printing "no checks reported" with exit 1. Then the full loop for #1: a Worker (Cursor standing in for OpenCode) took it to PR #3 with green CI; the Reviewer (Codex) posted CHANGES REQUESTED with an inline finding and the label; the spec was fixed and the Worker revised; the Reviewer approved the new head; the Owner merged; `next` then chose #2. Boards created through the API start with every built-in workflow off, including "Item closed"; `setup-board` now detects that and prints the settings link (the GraphQL `workflows` query was checked live). Issue #2 (PR #4, 2026-12-18) ran the same loop including a second spec conflict settled on `main`; once "Item closed" was enabled, the merge moved #2 to Done by itself. `ci.yml` ran on every PR push, and `review-label.yml` skipped pushes when the PR had no `review-approved` and removed the label when a commit was pushed after it (throwaway PR #5).
- **Trial fixes (2026-12-18).** Six findings from the trial, built and covered by tests (83 in all):
  - `triforce start` merges new default-branch commits into the feature branch, so spec fixes reach open pull requests; a conflict is aborted and reported. The Worker re-reads the spec after a merge.
  - `triforce start` removes worktrees (and local branches) whose pull request merged, unless they hold local changes or commits, or the command runs inside them.
  - `triforce upgrade` (Owner only) clones the template named in `triforce.json` (written by `init-project`) or `--from`, copies `UPGRADE_FILES` onto a `triforce/upgrade-<sha>` branch, merges `AGENTS.md` keeping the project's Tool Bindings and Project Commands tables, reports `ci.yml` differences instead of overwriting, and opens a pull request. Files the template stopped shipping are not deleted. `AGENTS.md` rules 1 and 4 name it as the one exception.
  - The Planner checks edge cases and design against the numbered criteria before each approval; edge cases that define behaviour cite or become criteria.
  - A new project's first spec fills in the Project Commands and CI toolchain setup; `init-project` says so instead of asking the Owner to edit `AGENTS.md` on `main`.
  - The Worker leaves CI out of the PR description.
- Not yet exercised against live services:
  - Codex reading `.codex/config.toml` from the project (sandbox and network), and the Reviewer and Worker spec gate hooks in their live tools.
  - Each tool taking its role from Tool Bindings without being told, and OpenCode editing files in a worktree outside the directory it was opened in.
  - `triforce upgrade` against GitHub (`gh repo clone` of the template, `gh pr create`), and worktree cleanup against real merged pull requests.

## To do

- **Live trial follow-ups:** both issues are merged and Done. Still to try with real tools: OpenCode as the Worker (Cursor stood in), and `triforce ci` waiting on a real run (the Worker used it, but its output was not inspected); `pr checks --watch` is otherwise tested only against the fake `gh`.

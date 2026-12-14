# Template status

What the template does, what has been verified, and what is left. Design notes: [spec-gate/](spec-gate/) and [agent-workflow.md](agent-workflow.md).

## Baseline

- **Template mode.** `.triforce/TEMPLATE.md` marks this repository as the template source; the spec gate allows every edit while it exists and `origin` is `c0reysc0tt/triforce`. `scripts/init-project` turns a copy into a project: it refuses to run in the template, deletes `.triforce/`, writes a starter `README.md`, runs `triforce setup-board` (a failure there is reported, not fatal) and lists the manual steps. A copy that has not been initialised is gated, and the gate's messages point to `init-project`.
- **Spec gate.** `scripts/check-spec-gate.py` allows `specs/` and `docs/` on any branch, and other repository files only on `feat/<issue>-<slug>` with non-blank `specs/<slug>/{requirements,design,tasks}.md`. It judges each file by its own worktree and ignores paths outside gated repositories. Every bound tool's hook shares it. It does not see shell writes; `AGENTS.md` forbids them as a bypass.
- **Roles and tool bindings.** `AGENTS.md` defines the Owner, Planner, Worker and Reviewer roles and binds each agent role to a tool with its role profile and spec gate hook. Each agent finds its own row at session start. Shipped docs refer to roles.
- **Workflow.** `AGENTS.md` (Workflow, collaboration rules) and `docs/triforce.md` describe it; `scripts/triforce` implements every step: `next`, `start`, `status`, `check`, `ci`, `review`, `setup-board`. The board is one personal GitHub Project (Ready, In Progress, In Review, Done) recorded in `triforce.json`. Worktrees live at `../<repo>.worktrees/feat/<n>-<slug>`. The Reviewer posts a COMMENT review with a verdict line and reviewed head, and sets `review-approved` or `review-changes`; `.github/workflows/review-label.yml` removes `review-approved` on new commits. `.github/workflows/ci.yml` runs Project Commands (`check setup`, `check full`) and, in the template only, the template checks.
- **Role profiles.** Planner (`.claude/agents/tpo.md`, with the spec workflow skill): numbered criteria, pushes the approved spec, writes PR-sized issues in a fixed format, sets them Ready. Worker (`.opencode/agents/worker.md`): next/start, fast checks, PR with criteria checklist, In Review, CI wait with a two-attempt cap, addressing reviews. Reviewer (`.codex/agents/reviewer.toml`, sandbox settings in `.codex/config.toml`): three-part review, posts through `triforce review`.

## Verified

- Template checks in `TEMPLATE.md`: 70 tests. `scripts/triforce` is tested against real Git repositories (bare origin, worktrees, rebase onto pushed commits) and a fake `gh` (`.triforce/tests/fake_gh.py`).
- CI on the template's `main` passes, template checks included.
- Live trial (`c0reysc0tt/triforce-trial`, 2026-12-14): `gh repo create --template`; the gate blocking an uninitialised copy with the `init-project` hint; `init-project` creating board #1 "Triforce" with Ready / In Progress / In Review / Done through the `updateProjectV2Field` mutation, linking the repository and creating both labels; `triforce status` adding issues to the board; `project item-list` JSON matching what `next` reads (`status`, `content.type`, `content.number`, `content.url`); `next` choosing #1; `gh pr checks` printing "no checks reported" with exit 1. Then the full loop for #1: a Worker (Cursor standing in for OpenCode) took it to PR #3 with green CI; the Reviewer (Codex) posted CHANGES REQUESTED with an inline finding and the label; the spec was fixed and the Worker revised; the Reviewer approved the new head; the Owner merged; `next` then chose #2. Boards created through the API start with every built-in workflow off, including "Item closed"; `setup-board` now detects that and prints the settings link (the GraphQL `workflows` query was checked live).
- Not yet exercised against live services:
  - `pr checks --watch` on a real CI run.
  - The two GitHub Actions workflows.
  - Codex reading `.codex/config.toml` from the project (sandbox and network), and the Reviewer and Worker spec gate hooks in their live tools.
  - Each tool taking its role from Tool Bindings without being told, and OpenCode editing files in a worktree outside the directory it was opened in.

## To do

- **Project Commands on day one.** `init-project` tells the Owner to fill in Project Commands, but `AGENTS.md` is gated on `main`, so an agent cannot do it outside a feature. Options: `init-project` asks for the commands interactively; or the Planner's first spec in a new project always includes them (the trial does this, R4 of `word-count`). Decide after the trial.
- **Spec updates reaching open branches.** `triforce start` rebases onto the feature branch's remote only, so a spec fix pushed to the default branch during review is not in the Worker's worktree (trial: PR #3, design fix b6eeed7). Fix: `start` merges the default branch into the feature branch when it is behind, and the Worker profile says to re-read the spec after `start`.
- **CI box in the PR description.** The Worker leaves "CI `check full`" unticked after `triforce ci` passes (trial PR #3). Fix: the Worker profile ticks it, or the PR template drops the CI line since GitHub already shows CI.
- **Template updates for existing projects.** A project keeps the `scripts/`, profiles and `AGENTS.md` sections it was created with; `triforce-trial` still has the pre-fix `triforce start`. Needs a way to pull template updates into a project (for example `triforce upgrade` fetching shipped files from the template repository on a feature branch).
- **Worktree cleanup.** Merged branches leave their worktrees behind (`triforce-trial.worktrees/feat/1-word-count`). Option: `triforce start` or a `triforce clean` removes worktrees whose PR is merged.
- **Live trial, continued:** in `triforce-trial`, issues #1 and #2 (`word-count`, #2 blocked by #1) are Ready. #1 is done. Remaining: #2 through the same loop, with a push after approval to exercise the stale-approval label workflow, and the "Item closed" workflow once the Owner turns it on. Fix whatever the unverified list turns up.

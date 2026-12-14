# Template status

What the template does, what has been verified, and what is left. Design notes: [spec-gate/](spec-gate/) and [agent-workflow.md](agent-workflow.md).

## Baseline

- **Template mode.** `.triforce/TEMPLATE.md` marks this repository as the template source; the spec gate allows every edit while it exists and `origin` is `c0reysc0tt/triforce`. `scripts/init-project` turns a copy into a project: it refuses to run in the template, deletes `.triforce/`, writes a starter `README.md`, runs `triforce setup-board` (a failure there is reported, not fatal) and lists the manual steps. A copy that has not been initialised is gated, and the gate's messages point to `init-project`.
- **Spec gate.** `scripts/check-spec-gate.py` allows `specs/` and `docs/` on any branch, and other repository files only on `feat/<issue>-<slug>` with non-blank `specs/<slug>/{requirements,design,tasks}.md`. It judges each file by its own worktree and ignores paths outside gated repositories. Every bound tool's hook shares it. It does not see shell writes; `AGENTS.md` forbids them as a bypass.
- **Roles and tool bindings.** `AGENTS.md` defines the Owner, Planner, Worker and Reviewer roles and binds each agent role to a tool with its role profile and spec gate hook. Each agent finds its own row at session start. Shipped docs refer to roles.
- **Workflow.** `AGENTS.md` (Workflow, collaboration rules) and `docs/triforce.md` describe it; `scripts/triforce` implements every step: `next`, `start`, `status`, `check`, `ci`, `review`, `setup-board`. The board is one personal GitHub Project (Ready, In Progress, In Review, Done) recorded in `triforce.json`. Worktrees live at `../<repo>.worktrees/feat/<n>-<slug>`. The Reviewer posts a COMMENT review with a verdict line and reviewed head, and sets `review-approved` or `review-changes`; `.github/workflows/review-label.yml` removes `review-approved` on new commits. `.github/workflows/ci.yml` runs Project Commands (`check setup`, `check full`) and, in the template only, the template checks.
- **Role profiles.** Planner (`.claude/agents/tpo.md`, with the spec workflow skill): numbered criteria, pushes the approved spec, writes PR-sized issues in a fixed format, sets them Ready. Worker (`.opencode/agents/worker.md`): next/start, fast checks, PR with criteria checklist, In Review, CI wait with a two-attempt cap, addressing reviews. Reviewer (`.codex/agents/reviewer.toml`, sandbox settings in `.codex/config.toml`): three-part review, posts through `triforce review`.

## Verified

- Template checks in `TEMPLATE.md`: 66 tests. `scripts/triforce` is tested against real Git repositories (bare origin, worktrees, rebase onto pushed commits) and a fake `gh` (`.triforce/tests/fake_gh.py`).
- Not yet exercised against live services:
  - `gh` behaviour the script relies on: `project item-list` JSON (`status` key, `content.url`), `project field-list`, `project link`, the `updateProjectV2Field` mutation for a new board's Status options, `pr checks --watch` exit codes and its "no checks reported" message.
  - The board's default "Item closed" → Done workflow.
  - The two GitHub Actions workflows.
  - Codex reading `.codex/config.toml` from the project (sandbox and network), and the Reviewer and Worker spec gate hooks in their live tools.
  - Each tool taking its role from Tool Bindings without being told, and OpenCode editing files in a worktree outside the directory it was opened in.
  - `gh repo create --template` from this repository.

## To do

- **Live trial:** with OpenCode installed and `gh auth refresh -s project` done, create a throwaway project from the template and run one issue from spec to merge. Fix whatever the unverified list above turns up.

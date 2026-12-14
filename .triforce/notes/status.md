# Template status

What the template does, what has been verified, and what is left to build. Design notes: [spec-gate/](spec-gate/) and [agent-workflow.md](agent-workflow.md).

## Baseline

- **Template mode.** `.triforce/TEMPLATE.md` marks this repository as the template source; the spec gate allows every edit while it exists and `origin` is `c0reysc0tt/triforce`. `scripts/init-project` turns a copy into a project: it refuses to run in the template, deletes `.triforce/`, writes a starter `README.md` and lists the manual steps. A copy that has not been initialised is gated, and the gate's messages point to `init-project`.
- **Spec gate.** `scripts/check-spec-gate.py` allows `specs/` and `docs/` on any branch, and other repository files only on `feat/<issue>-<slug>` with non-blank `specs/<slug>/{requirements,design,tasks}.md`. It judges each file by its own worktree and ignores paths outside gated repositories. The Claude, Codex and OpenCode hooks share it. It does not see shell writes; `AGENTS.md` forbids them as a bypass.
- **Roles and tool bindings.** `AGENTS.md` defines the Owner, Planner, Worker and Reviewer roles and binds each agent role to a tool (Claude Code, OpenCode, Codex) with its role profile and spec gate hook. Each agent finds its own row at session start, so the Owner can open the tools any way they like. Shipped docs refer to roles; `docs/triforce.md` explains how to give a role to another tool.
- **Planner profile** (`.claude/agents/tpo.md`): runs the spec workflow skill with a pause after each phase and writes issues that carry the whole handoff.
- **Worker profile** (`.opencode/agents/worker.md`) and **Reviewer profile** (`.codex/agents/reviewer.toml`): written for hand-carried handoffs; the agent workflow rewrites them.
- **Shipped docs.** `AGENTS.md` (rules, roles, tool bindings, blank Project Commands), `docs/triforce.md` (roles, setup, changing tools, workflow), `docs/README.md` (starter).

## Verified

- Template checks in `TEMPLATE.md`: 34 tests covering the spec gate, template mode and `init-project`.
- Not yet exercised: the Worker and Reviewer spec gate hooks in their live tools, a tool taking its role from Tool Bindings without being told, `gh repo create --template` from this repository.

## To build

- **Agent workflow** per [agent-workflow.md](agent-workflow.md): issues on a GitHub Project board, "next issue" for the worker, reviewer verdicts and labels on the PR, CI for the full suite, `scripts/start-issue` and `scripts/issue-status`. The Worker and Reviewer profiles and `docs/triforce.md`'s Workflow section change with it.
- **Board and labels in `init-project`**, once the workflow defines them.
- **Owner setup:** install OpenCode, sign in to all three tools, and run one issue end to end in a throwaway project.

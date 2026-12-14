# Template status

What the template does, what has been verified, and what is left to build. Design notes: [spec-gate/](spec-gate/) and [agent-workflow.md](agent-workflow.md).

## Baseline

- **Template mode.** `.triforce/TEMPLATE.md` marks this repository as the template source; the spec gate allows every edit while it exists and `origin` is `c0reysc0tt/triforce`. `scripts/init-project` turns a copy into a project: it refuses to run in the template, deletes `.triforce/`, writes a starter `README.md` and lists the manual steps. A copy that has not been initialised is gated, and the gate's messages point to `init-project`.
- **Spec gate.** `scripts/check-spec-gate.py` allows `specs/` and `docs/` on any branch, and other repository files only on `feat/<issue>-<slug>` with non-blank `specs/<slug>/{requirements,design,tasks}.md`. It judges each file by its own worktree and ignores paths outside gated repositories. The Claude, Codex and OpenCode hooks share it. It does not see shell writes; `AGENTS.md` forbids them as a bypass.
- **Planner.** Claude Code launches with the [TPO profile](../../.claude/agents/tpo.md). It follows the shared spec workflow skill, pauses for approval at each phase, and prepares worker and reviewer handoffs.
- **Worker.** OpenCode runs the worker profile with `opencode-go/deepseek-v4.1-pro`.
- **Reviewer.** Codex launches with `--sandbox read-only`. Its [reviewer profile](../../.codex/agents/reviewer.toml) checks the issue, the approved requirements and design, and the diff for the intended base and exact head, and reports findings in its session.
- **Launcher.** `scripts/triforce-cli` opens the three tools in one tmux session from the current directory.
- **Shipped docs.** `AGENTS.md` (rules, blank Project Commands), `docs/triforce.md` (tool setup and workflow), `docs/README.md` (starter).

## Verified

- Template checks in `TEMPLATE.md`: 34 tests covering the spec gate, template mode and `init-project`.
- Launcher shell syntax, OpenCode config parsing, TPO frontmatter.
- Not yet exercised: a live OpenCode or Codex hook, Codex reviewer delegation, a full three-window run, `gh repo create --template` from this repository.

## To build

- **Agent workflow** per [agent-workflow.md](agent-workflow.md): issues on a GitHub Project board, "next issue" for the worker, reviewer verdicts and labels on the PR, CI for the full suite, `scripts/start-issue` and `scripts/issue-status`. The worker, reviewer and planner profiles and `docs/triforce.md`'s Workflow section change with it. Its open questions need the owner's answers.
- **Board and labels in `init-project`**, once the workflow defines them.
- **Launcher:** tmux window numbering (`select-window :1` fails with the default base index 0), re-running while a session exists, executable bit, and starting the worker in the right worktree.
- **OpenCode config:** schema URL should be `https://opencode.ai/config.json`; the model choice is per project or per user.
- **GitHub:** mark `c0reysc0tt/triforce` as a template repository so `gh repo create --template` works.
- **Owner setup:** install OpenCode, sign in to all three tools, and run one issue end to end in a throwaway project.
- Optional `triforce` zsh wrapper in the dotfiles repo that finds the active worktree and runs its launcher.

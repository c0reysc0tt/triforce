# Triforce

A project template for spec-driven, Agile-style solo development with three AI coding tools in fixed roles: Claude Code plans and writes specs with you, OpenCode implements issues, and Codex reviews pull requests. GitHub issues, pull requests, comments and CI carry every handoff, and you decide what merges.

## Start a project

```sh
gh repo create <name> --private --template c0reysc0tt/triforce --clone
cd <name>
bash scripts/init-project
```

`init-project` removes the template's own files (`.triforce/`), writes a starter README and lists the remaining steps: fill in the Project Commands table in `AGENTS.md` and set up the tools as described in [docs/triforce.md](docs/triforce.md).

## What a project gets

- [AGENTS.md](AGENTS.md): the rules all three tools follow, and the project's commands.
- A spec gate (`scripts/check-spec-gate.py`) wired into the edit tools of all three tools: code changes need a `feat/<issue>-<slug>` branch with a complete `specs/<slug>/`.
- Role profiles: the Claude planner (`.claude/agents/tpo.md`), the OpenCode worker (`.opencode/agents/worker.md`) and the Codex reviewer (`.codex/agents/reviewer.toml`), plus the shared spec workflow skill (`.agents/skills/spec-workflow/`).
- `scripts/triforce-cli`, which opens the three tools in one tmux session.

## Working on the template

See [.triforce/TEMPLATE.md](.triforce/TEMPLATE.md).

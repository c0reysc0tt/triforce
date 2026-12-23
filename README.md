# Triforce

A project template for spec-driven, Agile-style solo development with three AI agents: a Planner writes specs with you, a Worker implements issues, and a Reviewer reviews pull requests. Each session chooses its role. Claude Code, OpenCode and Codex are the default suggested tools. GitHub issues, pull requests, comments and CI carry every handoff, and you decide what merges.

## Start a project

```sh
gh repo create <name> --private --template c0reysc0tt/triforce --clone
cd <name>
bash scripts/init-project
```

`init-project` removes the template's own files (`.triforce/` and its MIT `LICENSE`, so you choose your project's license), records the template for later upgrades, writes a starter README, sets up your board and lists the remaining steps: set up the tools as described in [docs/triforce.md](docs/triforce.md), then plan the first feature, whose spec also fills in the Project Commands in `AGENTS.md`.

## What a project gets

- [AGENTS.md](AGENTS.md): the rules every agent follows, how a session chooses a role, the suggested tools, and the project's commands.
- A spec gate (`scripts/check-spec-gate.py`) wired into each tool's file edits: code changes need a `feat/<issue>-<slug>` branch with a complete `specs/<slug>/`.
- `scripts/triforce`, which runs every workflow step (next issue, claim and worktree, board status, checks, CI wait, review posting), template upgrades, and GitHub Actions for CI and stale-approval cleanup.
- Tool-neutral role files (`.agents/roles/planner.md`, `.agents/roles/worker.md`, `.agents/roles/reviewer.md`), a thin wrapper for each default tool (`.claude/agents/tpo.md`, `.opencode/agents/worker.md`, `.codex/agents/reviewer.toml`), and the shared spec workflow skill (`.agents/skills/spec-workflow/`). [docs/triforce.md](docs/triforce.md) explains the role menu and how to give a role to a different tool.

## Status

Tested end to end with Claude Code as the Planner, Codex as the Reviewer and Cursor standing in as the Worker, in a live project: specs, issues on the board, worktrees, pull requests, CI, review verdicts and labels, revisions and template upgrades. OpenCode as the Worker, including its spec gate plugin, has not been run yet.

## License

[MIT](LICENSE). Projects created from the template do not inherit it.

## Working on the template

See [.triforce/TEMPLATE.md](.triforce/TEMPLATE.md).

# The Triforce workflow

Triforce is a spec-driven, Agile-style workflow for one developer and three AI agents. Each agent has a fixed role and runs on its own tool and subscription; GitHub issues, pull requests, comments and CI carry every handoff, and you decide what merges.

## Roles

| Role | Does | Default tool |
| --- | --- | --- |
| Owner (you) | Approves specs, can do any step yourself, merges | — |
| Planner | Writes specs with you; turns approved work into GitHub issues | Claude Code |
| Worker | Implements one issue on its feature branch; opens the pull request | OpenCode |
| Reviewer | Reviews pull requests against the issue and spec | Codex |

The Tool Bindings table in [AGENTS.md](../AGENTS.md) is the source of truth for which tool holds which role, where its role profile lives, and how the spec gate is wired into it.

## Setup

You need `git`, `gh` (signed in with `gh auth login`), `python3` for the spec gate, and the tool for each role, signed in with its own account. For the defaults:

- Claude Code: [authentication](https://code.claude.com/docs/en/authentication)
- OpenCode: [Go setup](https://opencode.ai/docs/console/go/#how-it-works)
- Codex: [authentication](https://developers.openai.com/codex/auth)

Keep tokens and API keys out of the repository, issues and pull requests.

Open each tool however you like (terminal tabs, a multiplexer, an editor extension) in the project or one of its worktrees. Each tool reads `AGENTS.md`, finds its row in Tool Bindings and takes that role.

## Using a different tool for a role

1. Change the role's row in Tool Bindings in `AGENTS.md`.
2. Give the tool the role's profile in its own format; the existing profile is the reference.
3. Wire the spec gate into the tool's file-editing hook: call `python3 scripts/check-spec-gate.py` with the hook's JSON on stdin (`tool_input` with `file_path` or a patch, and `cwd`) or with `--path <files>`. Exit code 2 means the edit is blocked.
4. Make sure the tool reads `AGENTS.md`, or point its own instruction file at it.

## Workflow

1. **Spec.** You and the Planner agree requirements, design and tasks under `specs/<slug>/`, one phase at a time. The Planner tracks the approved work in GitHub issues that carry everything the Worker needs.
2. **Build.** The Worker takes an issue, works on `feat/<issue>-<slug>` in its own worktree, runs the fast checks from Project Commands, and opens a pull request that closes the issue.
3. **Review.** The Reviewer checks the pull request against the issue, the spec and general code quality.
4. **Merge.** You merge, or ask the Worker to address the review.

The spec gate keeps code changes on feature branches with complete specs. See [AGENTS.md](../AGENTS.md) for the rules every agent follows and [README.md](README.md) in this folder for agent-maintained project context.

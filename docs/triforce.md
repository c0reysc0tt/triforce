# The Triforce workflow

Triforce is a spec-driven solo development setup. Claude Code plans the work, OpenCode implements scoped tasks, and Codex performs an independent review. You approve the spec and decide what to merge on GitHub.

## Setup

Install `tmux`, `gh`, `python3`, `claude`, `opencode`, and `codex` and make them available on your PATH. Authenticate `gh` for issue tracking and GitHub access. Sign in to each AI CLI on the machine where you run the launcher.

1. **Claude Code (Claude Pro)** — Start `claude`, run `/login`, and sign in with your Claude account. [Claude Code authentication](https://code.claude.com/docs/en/authentication)
2. **OpenCode (OpenCode Go)** — Subscribe to Go in the OpenCode Console. Start `opencode`, run `/connect`, select OpenCode, and sign in. Use `/models` to confirm your Go models are available. [OpenCode Go setup](https://opencode.ai/docs/console/go/#how-it-works)
3. **Codex (ChatGPT Plus)** — Run `codex login` and complete browser sign-in with your ChatGPT account. Check the active authentication method with `codex login status`. [Codex authentication](https://developers.openai.com/codex/auth)

The launcher uses the credentials saved by each CLI. Keep tokens and API keys out of the repository, issue text, and handoff notes.

From the repository root, open the three tmux windows:

```sh
bash scripts/triforce-cli
```

## Workflow

1. Use **1-TPO-Claude** to agree on requirements, design, and tasks under `specs/<slug>/` and track the approved work in a GitHub issue.
2. Use **2-Worker-Go** to implement the scoped tasks. The launcher starts in your current directory, so verify the worker is in the isolated `feat/<issue>-<slug>` worktree before assigning implementation.
3. Use **3-Review-Codex** to review the issue, approved spec, intended base, and exact implementation commit. Explicitly ask Codex to delegate to `reviewer` for the spec-aware review. Use native `/review` for standard diff review. Keep findings in the Codex session and handle GitHub approval and merge yourself.

See [AGENTS.md](../AGENTS.md) for the rules every agent follows and [README.md](README.md) in this folder for agent-maintained project context.

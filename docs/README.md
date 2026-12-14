# Project documentation and agent context

Use this directory for durable project context, decisions, and operating notes that will help the next session. Record what was verified and what remains open. Feature requirements, design, and tasks live in `specs/<slug>/`, with approved work tracked in GitHub issues. Keep credentials and raw session transcripts out of these notes.

## Current baseline

- Claude Code launches with the [TPO profile](../.claude/agents/tpo.md). It reads the shared spec workflow, pauses for approval at each phase, and prepares manual worker and reviewer handoffs.
- OpenCode runs the worker profile with `opencode-go/deepseek-v4.1-pro`. The launcher opens all three roles from the same starting directory.
- Codex launches with `--sandbox read-only`. Its [reviewer profile](../.codex/agents/reviewer.toml) checks the GitHub issue, approved requirements and design, and diff for the intended base and exact head. It reports severity, file and line, and the reviewed SHA in session. The duplicate OpenCode reviewer was removed.
- The spec gate (`scripts/check-spec-gate.py`, spec in `specs/spec-gate/`, issue #1) allows `specs/` and `docs/` on any branch and other repository files only on `feat/<issue>-<slug>` with a complete `specs/<slug>/`. It judges each file by its own worktree and ignores paths outside gated repositories. `tests/test_check_spec_gate.py` covers it; the Claude, Codex and OpenCode hooks share it. The unused Bash hook was removed.
- `AGENTS.md` has a Project Commands section that agents use for fast checks and the full suite.
- Local checks covered launcher shell syntax, OpenCode config parsing, and TPO frontmatter. A live Claude profile load, Codex reviewer delegation, and full three-window run remain to be tested.

## Open work

- Update the worker and launcher so implementation runs in the intended isolated worktree. The worker profile currently allows it to create a branch in the current checkout.
- The spec gate does not see shell writes (`cat >`, `sed -i`); `AGENTS.md` forbids using them to get around it. Decide whether that is enough.
- Correct the OpenCode schema URL to `https://opencode.ai/config.json`.
- Install or make `claude` and `opencode` available on PATH, sign in, and exercise all three tmux windows and the review handoff.
- Add the optional `triforce` zsh wrapper in the dotfiles repo. Have it resolve the active Git worktree and invoke its launcher with Bash.

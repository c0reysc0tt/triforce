# Project documentation and agent context

Use this directory for durable project context, decisions, and operating notes that will help the next session. Record what was verified and what remains open. Feature requirements, design, and tasks live in `specs/<slug>/`, with approved work tracked in GitHub issues. Keep credentials and raw session transcripts out of these notes.

## Current baseline

- Claude Code launches with the [TPO profile](../.claude/agents/tpo.md). It reads the shared spec workflow, pauses for approval at each phase, and prepares manual worker and reviewer handoffs.
- OpenCode runs the worker profile with `opencode-go/deepseek-v4.1-pro`. The launcher opens all three roles from the same starting directory.
- Codex launches with `--sandbox read-only`. Its [reviewer profile](../.codex/agents/reviewer.toml) checks the GitHub issue, approved requirements and design, and diff for the intended base and exact head. It reports severity, file and line, and the reviewed SHA in session. The duplicate OpenCode reviewer was removed.
- Local checks covered launcher shell syntax, OpenCode config parsing, and TPO frontmatter. A live Claude profile load, Codex reviewer delegation, and full three-window run remain to be tested.

## Open work

- Update the worker and launcher so implementation runs in the intended isolated worktree. The worker profile currently allows it to create a branch in the current checkout.
- Bind the Python spec gate to the approved spec for the current feature. It currently accepts any nonempty Markdown file under `specs/`. Review the unused Bash hook and coverage of shell writes outside edit-tool hooks.
- Correct the OpenCode schema URL to `https://opencode.ai/config.json`.
- Install or make `claude` and `opencode` available on PATH, sign in, and exercise all three tmux windows and the review handoff.
- Add the optional `triforce` zsh wrapper in the dotfiles repo. Have it resolve the active Git worktree and invoke its launcher with Bash.

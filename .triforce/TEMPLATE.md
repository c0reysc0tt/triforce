---
template_repo: c0reysc0tt/triforce
---

# Working on the Triforce template

This repository is the Triforce template source. The lifecycle in `AGENTS.md` (specs, issues, feature worktrees, PRs, Reviewer sign-off) applies to projects created from the template, not to the template itself.

## Rules for the template

- Work directly on `main`. No GitHub issues, PRs, worktrees, phase approvals or task breakdowns are needed.
- The spec gate allows every edit here: `scripts/check-spec-gate.py` switches off while this file exists and `origin` is the `template_repo` above. In a copy with any other `origin` the gate stays on and tells the owner to run `scripts/init-project`.
- Keep shipped files generic. Anything about building the template lives under `.triforce/`, which `scripts/init-project` deletes. `specs/` stays empty and `docs/README.md` stays a starter.
- Write documents as descriptions of how the system works, without before/after framing.
- Stay tool-agnostic: shipped files name roles (Planner, Worker, Reviewer), not tools, except the Tool Bindings table in `AGENTS.md` and each tool's own config files. Do not prescribe how the Owner opens or arranges their tools.
- Scripts never destroy what Git cannot give back unless the Owner asks for it by name. Uncommitted changes, untracked files, ignored files and unpushed commits count as the Owner's: before `git worktree remove`, `reset --hard`, `clean`, `rmtree`, a forced push or a merge abort, check for them and stop or keep the worktree if any exist. `git worktree remove` without `--force` still deletes ignored files, and a plain `git merge` overwrites an ignored file when the incoming commit tracks its path: merges use `--no-overwrite-ignore`, and rebases are not used. Every such guard gets a test that fails when the guard is removed.
- Every `gh` listing passes `--limit` (`LIST_LIMIT` in `scripts/triforce`): `gh` returns 30 entries by default, and the shared board holds every project's issues.
- Before committing, run the template checks below and keep them passing.

## Template checks

CI runs these too, in the Template checks step.

| Purpose | Command |
| --- | --- |
| Lint | `python3 -m py_compile scripts/check-spec-gate.py scripts/triforce .triforce/tests/*.py && bash -n scripts/init-project` |
| Tests | `python3 -m unittest discover -s .triforce/tests` |

## Layout

| Path | Ships to projects | Purpose |
| --- | --- | --- |
| `AGENTS.md`, `.agents/`, `.claude/`, `.codex/`, `.opencode/`, `opencode.jsonc` | yes | Rules, roles, tool bindings, role profiles, skills and spec gate hooks |
| `scripts/` | yes | Spec gate, `triforce` (workflow commands), `init-project` |
| `.github/workflows/` | yes | CI (Project Commands; template checks only while this file exists) and the stale-approval label cleaner |
| `triforce.json` | yes (board `null` until `init-project`) | Which board the workflow uses |
| `docs/` | yes | `README.md` starter and `triforce.md` (roles, setup, workflow, commands) |
| `specs/` | yes (empty) | Project specs |
| `README.md` | replaced by `init-project` | Template introduction |
| `.triforce/` | no (deleted by `init-project`) | This file, design notes (`notes/`), status (`notes/status.md`), template tests (`tests/`) |

## Starting a project from the template

```sh
gh repo create <name> --private --template c0reysc0tt/triforce --clone
cd <name>
bash scripts/init-project
```

`init-project` refuses to run in the template itself. It deletes `.triforce/`, writes a starter `README.md`, sets up the board (`scripts/triforce setup-board`), and lists the remaining manual steps.

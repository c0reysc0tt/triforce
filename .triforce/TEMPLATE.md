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
- Before committing, run the template checks below and keep them passing.

## Template checks

| Purpose | Command |
| --- | --- |
| Lint | `python3 -m py_compile scripts/check-spec-gate.py .triforce/tests/*.py && bash -n scripts/init-project` |
| Tests | `python3 -m unittest discover -s .triforce/tests` |

## Layout

| Path | Ships to projects | Purpose |
| --- | --- | --- |
| `AGENTS.md`, `.agents/`, `.claude/`, `.codex/`, `.opencode/`, `opencode.jsonc` | yes | Rules, roles, tool bindings, role profiles, skills and spec gate hooks |
| `scripts/` | yes | Spec gate, `init-project` |
| `docs/` | yes | `README.md` starter and `triforce.md` (tool setup and workflow) |
| `specs/` | yes (empty) | Project specs |
| `README.md` | replaced by `init-project` | Template introduction |
| `.triforce/` | no (deleted by `init-project`) | This file, design notes (`notes/`), status (`notes/status.md`), template tests (`tests/`) |

## Starting a project from the template

```sh
gh repo create <name> --private --template c0reysc0tt/triforce --clone
cd <name>
bash scripts/init-project
```

`init-project` refuses to run in the template itself. It deletes `.triforce/`, writes a starter `README.md`, and lists the remaining manual steps.

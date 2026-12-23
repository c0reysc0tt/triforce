---
template_repo: c0reysc0tt/triforce
---

# Working on the Triforce template

This repository is the Triforce template source. The lifecycle in `AGENTS.md` (specs, issues, feature worktrees, PRs, Reviewer sign-off) applies to projects created from the template, not to the template itself.

## Rules for the template

- The Owner and the Planner may work directly on `main`, without issues, specs or PRs. Work handed to a Worker goes through an issue and a reviewed PR instead (see Worker changes below).
- The spec gate allows every edit here: `scripts/check-spec-gate.py` switches off while this file exists and `origin` is the `template_repo` above. In a copy with any other `origin` the gate stays on and tells the owner to run `scripts/init-project`.
- Keep shipped files generic. Anything about building the template lives under `.triforce/`, which `scripts/init-project` deletes. `specs/` stays empty and `docs/README.md` stays a starter.
- Write documents as descriptions of how the system works, without before/after framing.
- Stay tool-agnostic: shipped files name roles (Planner, Worker, Reviewer), not tools, except the Tool Bindings table in `AGENTS.md` and each tool's own config files. Do not prescribe how the Owner opens or arranges their tools.
- Scripts never destroy what Git cannot give back unless the Owner asks for it by name. Uncommitted changes, untracked files, ignored files and unpushed commits count as the Owner's: before `git worktree remove`, `reset --hard`, `clean`, `rmtree`, a forced push or a merge abort, check for them and stop or keep the worktree if any exist. `git worktree remove` without `--force` still deletes ignored files, and a plain `git merge` overwrites an ignored file when the incoming commit tracks its path: merges use `--no-overwrite-ignore`, and rebases are not used. Every such guard gets a test that fails when the guard is removed.
- Every `gh` listing passes `--limit` (`LIST_LIMIT` in `scripts/triforce`): `gh` returns 30 entries by default, and the shared board holds every project's issues.
- When a review finding breaks a written rule that a check could catch, add the check as well as the fix.
- Before committing, run the template checks below and keep them passing.

## Worker changes

Larger changes are split by the Planner into PR-sized GitHub issues in this repository, each with its acceptance criteria and an Edge cases section: the inputs and situations the Reviewer is likely to probe, each with its expected behaviour and criterion. An issue's body is its spec: there is no `specs/` folder and no board here, so `scripts/triforce next`, `start` and `status` do not apply. The Owner names the issue ("work on #12").

Worker:
1. Read the issue and its parent issue (named on its `Parent:` line), and this file. If it says `Blocked by #<n>` and that issue is open, stop and say so.
2. Create a worktree from the latest `main`: `git fetch origin && git worktree add ../triforce.worktrees/feat/<n>-<slug> -b feat/<n>-<slug> origin/main`, and work only there. To resume, reuse it and merge `origin/main` into it with `git merge --no-overwrite-ignore origin/main`.
3. Implement the criteria with tests, following the rules above. Run the template checks below before each commit.
4. Push and open a PR whose body says `Closes #<n>` and, for each criterion, how it is met and which test shows it. Then run `scripts/triforce ci <pr>` and fix failures as in the Worker profile.
5. Address reviews on the same branch, as in the Worker profile.

Reviewer: review as in the Reviewer profile, with the issue and its parent standing in for the spec, and the template checks (run by CI) as the Project Commands. Check the rules above as well, especially the safety rule on destroying files and the shipped-files rule. Post with `scripts/triforce review`.

Loop mode, where the Planner starts Workers and Reviewers itself and merges approved PRs, is described in `notes/loop-mode.md`.

The Owner merges. After each merge the Planner updates `main`, ticks the slice in the parent issue's checklist, and runs `scripts/triforce clean` to list merged worktrees, then `scripts/triforce clean --yes` when they hold no ignored files the Owner might want (`start`, which removes them in projects, is not used here).

## Template checks

CI runs these in `.github/workflows/template-checks.yml` with Python 3.9, the lowest version the scripts support. Pull requests run on Linux only (`ubuntu-24.04`, since `ubuntu-latest` cannot install 3.9), because free macOS runners can queue for many minutes and the Worker waits for every check. macOS runs on pushes to `main`, weekly and on demand; if it fails, the Planner opens a fix issue.

| Purpose | Command |
| --- | --- |
| Lint | `python3 -m py_compile scripts/check-spec-gate.py scripts/triforce .triforce/tests/*.py && bash -n scripts/init-project` |
| Shell | `shellcheck --shell=bash scripts/init-project` (and `.githooks/pre-commit` when that file exists) |
| Pyflakes | `python3 -m pyflakes scripts/triforce scripts/check-spec-gate.py .triforce/tests/*.py` |
| Tests | `python3 -m unittest discover -s .triforce/tests` |

## Layout

| Path | Ships to projects | Purpose |
| --- | --- | --- |
| `AGENTS.md`, `.agents/`, `.claude/`, `.codex/`, `.opencode/`, `opencode.jsonc` | yes | Rules, roles, role files, tool bindings, role wrappers, skills and spec gate hooks |
| `scripts/` | yes | Spec gate, `triforce` (workflow commands), `init-project` |
| `.github/workflows/ci.yml`, `.github/workflows/review-label.yml` | yes | CI (Project Commands) and the stale-approval label cleaner |
| `.github/workflows/template-checks.yml` | no (deleted by `init-project`) | Template checks: compile, shellcheck, pyflakes, and the tests in `.triforce/tests/` |
| `triforce.json` | yes (board `null` until `init-project`) | Which board the workflow uses |
| `docs/` | yes | `README.md` starter, `triforce.md` (roles, setup, workflow, commands) and `review-lessons.md` (Worker self-check) |
| `specs/` | yes (empty) | Project specs |
| `README.md` | replaced by `init-project` | Template introduction |
| `.triforce/` | no (deleted by `init-project`) | This file, design notes (`notes/`), status (`notes/status.md`), template tests (`tests/`) |

## Starting a project from the template

```sh
gh repo create <name> --private --template c0reysc0tt/triforce --clone
cd <name>
bash scripts/init-project
```

`init-project` refuses to run in the template itself. It deletes `.triforce/` and `.github/workflows/template-checks.yml`, writes a starter `README.md`, sets up the board (`scripts/triforce setup-board`), and lists the remaining manual steps.

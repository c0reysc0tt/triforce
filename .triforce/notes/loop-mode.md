# Loop mode: the Planner drives Workers and Reviewers headlessly

In loop mode the Owner hands the Planner a queue of issues, and the Planner runs the whole Worker → Reviewer → merge cycle itself by starting the other roles' tools as background processes. The Owner checks in when they like and is asked only for decisions. Every handoff still goes through GitHub (PRs, review threads, labels), and each role still runs on its own tool and subscription: the Planner only starts the tools and reads results.

This note is about the template repository (no board; issues are named; see "Worker changes" in `../TEMPLATE.md`). It was first run on 2026-12-23 for #7, #8, #14 and #15.

## To resume

The Owner says something like "resume loop mode" or "steer #10–#13 to completion". Then:

1. `git pull` on `main`, and read the open issues and the parent's Slices checklist (`gh issue list`, `gh issue view <parent>`).
2. Check each issue against the Planner profile before starting a Worker on it: exact rules for anything the code must classify, which rule wins when two apply, how existing projects' copies migrate, and an Edge cases section. Most extra review rounds so far came from gaps here.
3. Pick the issues that can run now: unblocked, and not changing the same functions as another running issue (files are usually fine; one script function in two PRs means a conflict). Run at most about three at once.

## The commands

Logs and PID files go in the session scratchpad (`$L` below), never in the repository.

Worker (Cursor, default model):

```
nohup cursor-agent -p "You're the Worker. Work on #<n>. This is the Triforce template repository, so follow \"Worker changes\" in .triforce/TEMPLATE.md. Other Workers are working on <#a, #b> at the same time in their own worktrees and branches: never touch those. Stop once your PR is open and its CI has finished; report the PR number and CI result." --always-approve --output-format plain > $L/issue-<n>.log 2>&1 &
echo $! > $L/issue-<n>.pid
```

Reviewer (Codex). Its sandbox blocks GitHub, so it runs with full access; its role file forbids edits, pushes and merges:

```
nohup codex exec -s danger-full-access -C <repo> "You're the Reviewer. Review PR <p>. This is the Triforce template repository, so follow the Reviewer part of \"Worker changes\" in .triforce/TEMPLATE.md and the Reviewer role file. Post the review with scripts/triforce review, then stop and report the verdict." > $L/review-<p>.log 2>&1 &
echo $! > $L/review-<p>.pid
```

For a re-review, say "Re-review PR <p>" and name anything the Owner has accepted (for example a should-fix left as is).

Revision (a fresh Worker; resuming a Cursor session by ID failed without an xAI login, and the review threads carry the context):

```
"You're the Worker. Address the review on PR <p> (issue #<n>), as in the Worker role file and \"Worker changes\" in .triforce/TEMPLATE.md. Work only in that PR's existing worktree at ../triforce.worktrees/feat/<n>-<slug>. ... Stop once the fix is pushed and CI has finished; report the commit and CI result."
```

Waiting: one background shell per batch that loops `kill -0 $(cat $L/<name>.pid)` every 30 seconds and prints the log tails when all have exited. Read PIDs from the files rather than retyping them: a mistyped PID ends the wait at once. In zsh, unquoted variables are not split into words: pass arguments to a shell function instead of `set -- $pair`.

## Rules

- **Start each review as soon as its PR's CI is green**, not when the whole batch is done.
- **Merging (Owner's standing permission for loop mode):** merge only when Codex approved the current head, CI is green and the PR is mergeable, after reading the diff and agreeing. Use `gh pr merge <p> --squash --match-head-commit <sha>`. Merging over a must-fix needs the Owner.
- **After each merge:** `git pull`, `scripts/triforce clean` then `clean --yes`, tick the slice in the parent issue, close the parent when every slice is merged. Check the other open PRs: if one now conflicts, send its Worker to merge `origin/main` (`git merge --no-overwrite-ignore`) and get it re-reviewed (the push removes any approval).
- **Severities:** must-fix goes back to a Worker. A should-fix on a setup no real project would have, with a harmless failure, is left as is and named as accepted in the next review prompt; say so to the Owner. Lost or overwritten files are always must-fix.
- **Round limit:** before a PR's third round of changes, stop and ask the Owner. When asking, offer to give the Worker one rule that closes the whole class of findings, written out exactly in the prompt.
- **A finding that predates the PR** (the PR's review only exposed it) can be fixed by the Planner directly on `main` after the merge, with tests, if the Owner agrees.
- **Status questions:** answer from the logs, `ps`, and `gh pr list`/`gh pr view`, not by starting anything.

## Lessons from the first run

- Codex finds edge cases one per round when a rule is undefined. Spec the rule exactly, and when asking for a fix, ask for the class, not the example.
- Every PR that writes Owner files (upgrade, cleanup) attracts file-preservation findings: links, case-insensitive paths, ignored files, folders where files belong. Put those cases in the issue's Edge cases from the start.
- Parallel PRs touching the same script conflicted once per merge, costing a re-review each. Prefer running them one after another when they change the same functions.

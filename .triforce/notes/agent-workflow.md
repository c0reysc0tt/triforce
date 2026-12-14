# Agent workflow: requirements

Design notes for the template's workflow. The open questions at the end need the owner's answers before it is built.

## Context

Triforce is a template repository for solo, Agile-style development with three AI tools in fixed roles. The owner and Claude write a spec; Claude splits it into issues on a Kanban board; the owner tells OpenCode "next issue" and it delivers a tested PR; the owner tells Codex "review PR n" and it posts a verdict on the PR; the owner merges. Every handoff goes through GitHub (issues, PRs, comments, labels, CI), never through the owner's clipboard, and the owner can step in at any stage. A new project gets this workflow by starting from the template.

## Roles

- **Owner:** approves specs, can claim any issue or write any code, spec or test, decides when to merge.
- **Planner (Claude Code, `tpo`):** writes specs with the owner and creates issues.
- **Worker (OpenCode, `worker`):** implements one issue at a time and opens its PR.
- **Reviewer (Codex, `reviewer`):** reviews PRs and posts verdicts on GitHub.
- **CI (GitHub Actions):** runs checks that are too heavy or slow for an agent session.

## User stories

- As the owner, I want approved specs split into issues on a board, so that I can see what is ready, in progress, in review and done.
- As the owner, I want to say "next issue" to OpenCode and get a PR that meets the issue's criteria and passes checks, without pasting context.
- As the owner, I want to say "review PR n" to Codex and find its findings and verdict on the PR, so that I can resolve comments myself or send OpenCode to address them.
- As the owner, I want heavy tests to run in CI so that they do not use up agent quotas.
- As the owner, I want to take over any issue or branch by hand without the agents interfering.

## Acceptance criteria (EARS)

### Specs and issues (planner)

- **R1.** THE SYSTEM SHALL number every acceptance criterion in `specs/<slug>/requirements.md` (`R1`, `R2`, …) and keep the numbers stable once issues reference them.
- **R2.** WHEN the owner approves `tasks.md` THE planner SHALL create one GitHub issue per PR-sized slice of work. Each issue body SHALL contain: the spec path, the criteria it implements by number with a one-line summary each, the tasks it covers, and `Blocked by #n` for each prerequisite issue.
- **R3.** WHEN the planner creates an issue THE SYSTEM SHALL label it so it appears in the board's Ready column without manual steps.
- **R4.** WHEN a later change alters an issue's criteria THE planner SHALL update `requirements.md` in the same change, so issue and spec do not drift.

### Board

- **R5.** THE board SHALL be a GitHub Project with the statuses Ready, In Progress, In Review and Done.
- **R6.** WHEN an issue's PR is merged and the issue closes THE SYSTEM SHALL move it to Done automatically.
- **R7.** THE SYSTEM SHALL provide one command, usable by agents and the owner, that sets an issue's board status (`scripts/issue-status <n> <status>` or equivalent).
- **R8.** THE status column SHALL be the claim: agents SHALL take only Ready issues, and moving an issue to In Progress by hand reserves it for the owner.

### Implementation (worker)

- **R9.** WHEN told "next issue" THE worker SHALL pick the oldest open Ready issue whose `Blocked by` issues are all closed; IF none exists THE worker SHALL say so and stop.
- **R10.** WHEN the worker starts an issue THE SYSTEM SHALL set it to In Progress and create or reuse a worktree on `feat/<issue>-<slug>` at a fixed location, through one script (`scripts/start-issue <n>` or equivalent), so worktree setup is identical every time.
- **R11.** WHEN the worker resumes a branch THE worker SHALL fetch and rebase onto its remote branch first, so commits made by the owner are kept.
- **R12.** BEFORE opening a PR THE worker SHALL run the fast checks from `AGENTS.md` Project Commands until they pass, and SHALL NOT run the full suite locally when CI runs it.
- **R13.** WHEN the fast checks pass and the worker judges every listed criterion met THE worker SHALL commit, push, open a PR containing `Closes #<issue>` and a checklist stating how each listed criterion is met or tested, and set the issue to In Review.
- **R14.** WHEN CI fails on its PR THE worker SHALL read the failure, fix it and push, or report it as a blocker on the PR if it cannot.
- **R15.** WHEN told "address the review on PR n" THE worker SHALL read the PR's unresolved review comments, fix or reply to each one, and push.

### CI

- **R16.** WHEN a PR is opened or updated THE CI SHALL run the Project Commands' fast checks and full suite and report status on the PR.
- **R17.** THE CI workflow SHALL read its commands from one per-project place, so a new project changes commands in one file.

### Review (reviewer)

- **R18.** WHEN told "review PR n" THE reviewer SHALL check: (a) the issue's listed criteria are met and tested, and the PR stays within the issue's scope; (b) the change contradicts no requirement or design decision in the spec, inside or outside this issue; (c) correctness, security, error handling, test quality and CI status.
- **R19.** WHEN the issue and the spec disagree THE reviewer SHALL report it as a finding and not choose between them.
- **R20.** THE reviewer SHALL post its findings as one GitHub PR review, with inline comments on file and line where possible, ending with `Verdict: APPROVE` or `Verdict: CHANGES REQUESTED` and the reviewed head SHA.
- **R21.** WHEN the reviewer posts a verdict THE SYSTEM SHALL set the label `codex-approved` or `codex-changes` on the PR and remove the other.
- **R22.** WHEN new commits are pushed to a PR labelled `codex-approved` THE SYSTEM SHALL remove that label automatically, so an approval never covers unreviewed commits.
- **R23.** THE reviewer SHALL NOT edit files, push commits, merge, or close PRs or issues. It SHALL run with write access and network so it can use `gh`; its instructions limit it to reviewing.

### Owner in the loop

- **R24.** THE owner SHALL be able to write a spec, code, tests or a PR at any stage; the planner, worker and reviewer SHALL work from GitHub and Git state and SHALL NOT assume they produced the previous step.
- **R25.** `AGENTS.md` SHALL state the collaboration rules: status is the claim (R8), one writer per worktree at a time, new commits need a new review (R22), and criteria changes update the spec (R4).
- **R26.** THE owner SHALL never need to copy text between agent sessions: every handoff in this spec is an issue number, PR number, label, status or comment.

## Non-goals

- A separate GitHub account for agents, and formal GitHub approvals. Agents use the owner's `gh` login; the verdict label stands in for approval. (Can be added later without changing the workflow.)
- Enforced branch protection (not available for private repositories on the free plan). Merge discipline is the owner's.
- Automatic merging.
- Several workers in parallel. One worker issue at a time; the design should not preclude parallel workers later.
- Size tiers / a fast path for trivial changes.
- The tmux launcher, except where the design needs it to change.

## Edge cases

- Issue labelled Ready but its spec is missing or incomplete on `main`: the worker stops and reports it (the spec gate would block it anyway).
- The owner pushes to a branch while the worker is idle on it: R11 rebases onto it.
- Codex reviews while CI is still running: the verdict states CI status at review time; a failing CI result means CHANGES REQUESTED.
- A PR spanning two issues: the reviewer flags scope (R18a).
- `gh` lacks the `project` permission: the status command fails with a message telling the owner to run `gh auth refresh -s project`.

## Open questions for the owner

1. **Board scope:** one board per repository, or one personal board across all projects (issues filtered by repository)?
2. **Reviewer channel:** Codex CLI in the tmux window (as specified above), or Codex's GitHub integration (`@codex review` on the PR), or both? The CLI follows `reviewer.toml` and the verdict rules; the GitHub integration needs no window but follows its own review format.
3. **Worktree location:** `../<repo>.worktrees/<branch>` (outside the repository), or `.worktrees/<branch>` inside it (git-ignored)?
4. **Worker autonomy after the PR:** should the worker wait for CI and fix failures in the same session (R14), or stop after opening the PR and only fix CI when asked?

# Agent workflow: requirements

Design history for the template's workflow: the requirements and decisions it was built from. How it works is described in `docs/triforce.md` and `AGENTS.md`; this note records why.

## Context

Triforce is a template repository for solo, Agile-style development with three AI agents in fixed roles, each on its own tool and subscription. The owner and the Planner write a spec; the Planner splits it into issues on a Kanban board; the owner tells the Worker "next issue" and it delivers a tested PR; the owner tells the Reviewer "review PR n" and it posts a verdict on the PR; the owner merges. Every handoff goes through GitHub (issues, PRs, comments, labels, CI), never through the owner's clipboard, and the owner can step in at any stage. A new project gets this workflow by starting from the template.

## Roles

- **Owner:** approves specs, can claim any issue or write any code, spec or test, decides when to merge.
- **Planner** (default Claude Code): writes specs with the owner and creates issues.
- **Worker** (default OpenCode): implements one issue at a time and opens its PR.
- **Reviewer** (default Codex): reviews PRs and posts verdicts on GitHub.
- **CI (GitHub Actions):** runs checks that are too heavy or slow for an agent session.

Roles bind to tools only through Tool Bindings in `AGENTS.md`; nothing in this workflow depends on which tool holds a role or how the owner opens it.

## User stories

- As the owner, I want approved specs split into issues on a board, so that I can see what is ready, in progress, in review and done.
- As the owner, I want to say "next issue" to the Worker and get a PR that meets the issue's criteria and passes checks, without pasting context.
- As the owner, I want to say "review PR n" to the Reviewer and find its findings and verdict on the PR, so that I can resolve comments myself or send the Worker to address them.
- As the owner, I want heavy tests to run in CI so that they do not use up agent quotas.
- As the owner, I want to take over any issue or branch by hand without the agents interfering.

## Acceptance criteria (EARS)

### Specs and issues (planner)

- **R1.** THE SYSTEM SHALL number every acceptance criterion in `specs/<slug>/requirements.md` (`R1`, `R2`, …) and keep the numbers stable once issues reference them.
- **R2.** WHEN the owner approves `tasks.md` THE planner SHALL create one GitHub issue per PR-sized slice of work. Each issue body SHALL contain: the spec path, the criteria it implements by number with a one-line summary each, the tasks it covers, and `Blocked by #n` for each prerequisite issue.
- **R3.** WHEN the planner creates an issue THE SYSTEM SHALL label it so it appears in the board's Ready column without manual steps.
- **R4.** WHEN a later change alters an issue's criteria THE planner SHALL update `requirements.md` in the same change, so issue and spec do not drift.

### Board

- **R5.** THE board SHALL be one GitHub Project owned by the owner's account and shared by all their projects, with the statuses Ready, In Progress, In Review and Done. `scripts/init-project` SHALL link a new repository to it.
- **R6.** WHEN an issue's PR is merged and the issue closes THE SYSTEM SHALL move it to Done automatically.
- **R7.** THE SYSTEM SHALL provide one command, usable by agents and the owner, that sets an issue's board status (`scripts/issue-status <n> <status>` or equivalent).
- **R8.** THE status column SHALL be the claim: agents SHALL take only Ready issues, and moving an issue to In Progress by hand reserves it for the owner.

### Implementation (worker)

- **R9.** WHEN told "next issue" THE worker SHALL pick the oldest open Ready issue whose `Blocked by` issues are all closed; IF none exists THE worker SHALL say so and stop.
- **R10.** WHEN the worker starts an issue THE SYSTEM SHALL set it to In Progress and create or reuse a worktree on `feat/<issue>-<slug>` at `../<repo>.worktrees/<branch>` (beside the repository), through one script (`scripts/start-issue <n>` or equivalent), so worktree setup is identical every time.
- **R11.** WHEN the worker resumes a branch THE worker SHALL fetch and rebase onto its remote branch first, so commits made by the owner are kept.
- **R12.** BEFORE opening a PR THE worker SHALL run the fast checks from `AGENTS.md` Project Commands until they pass, and SHALL NOT run the full suite locally when CI runs it.
- **R13.** WHEN the fast checks pass and the worker judges every listed criterion met THE worker SHALL commit, push, open a PR containing `Closes #<issue>` and a checklist stating how each listed criterion is met or tested, and set the issue to In Review.
- **R14.** AFTER opening a PR THE worker SHALL wait for CI. WHEN CI fails THE worker SHALL read the failure, fix it and push; AFTER two failed fix attempts THE worker SHALL comment on the PR describing the blocker and stop.
- **R15.** WHEN told "address the review on PR n" THE worker SHALL read the PR's unresolved review comments, fix or reply to each one, and push.

### CI

- **R16.** WHEN a PR is opened or updated THE CI SHALL run the Project Commands' fast checks and full suite and report status on the PR.
- **R17.** THE CI workflow SHALL read its commands from one per-project place, so a new project changes commands in one file.

### Review (reviewer)

- **R18.** WHEN told "review PR n" THE reviewer SHALL check: (a) the issue's listed criteria are met and tested, and the PR stays within the issue's scope; (b) the change contradicts no requirement or design decision in the spec, inside or outside this issue; (c) correctness, security, error handling, test quality and CI status.
- **R19.** WHEN the issue and the spec disagree THE reviewer SHALL report it as a finding and not choose between them.
- **R20.** THE reviewer SHALL post its findings as one GitHub PR review, with inline comments on file and line where possible, ending with `Verdict: APPROVE` or `Verdict: CHANGES REQUESTED` and the reviewed head SHA.
- **R21.** WHEN the reviewer posts a verdict THE SYSTEM SHALL set the label `review-approved` or `review-changes` on the PR and remove the other.
- **R22.** WHEN new commits are pushed to a PR labelled `review-approved` THE SYSTEM SHALL remove that label automatically, so an approval never covers unreviewed commits.
- **R23.** THE reviewer SHALL review from its own tool's session, following its role profile. THE reviewer SHALL NOT edit files, push commits, merge, or close PRs or issues. It SHALL run with write access and network so it can use `gh`; its instructions limit it to reviewing.

### Owner in the loop

- **R24.** THE owner SHALL be able to write a spec, code, tests or a PR at any stage; the planner, worker and reviewer SHALL work from GitHub and Git state and SHALL NOT assume they produced the previous step.
- **R25.** `AGENTS.md` SHALL state the collaboration rules: status is the claim (R8), one writer per worktree at a time, new commits need a new review (R22), and criteria changes update the spec (R4).
- **R26.** THE owner SHALL never need to copy text between agent sessions: every handoff in this spec is an issue number, PR number, label, status or comment.
- **R27.** No shipped instruction SHALL depend on how a tool is launched or arranged (terminal, multiplexer, editor). Giving a role to another tool SHALL need only its Tool Bindings row, a role profile and a spec gate hook in that tool's format.

## Non-goals

- A separate GitHub account for agents, and formal GitHub approvals. Agents use the owner's `gh` login; the verdict label stands in for approval. (Can be added later without changing the workflow.)
- Enforced branch protection (not available for private repositories on the free plan). Merge discipline is the owner's.
- Automatic merging.
- Several workers in parallel. One worker issue at a time; the design should not preclude parallel workers later.
- Size tiers / a fast path for trivial changes.
- A launcher for the tools. The owner opens them however they like.
- Codex's GitHub review integration (`@codex review`). It can be added later as a second opinion.

## Edge cases

- Issue labelled Ready but its spec is missing or incomplete on `main`: the worker stops and reports it (the spec gate would block it anyway).
- The owner pushes to a branch while the worker is idle on it: R11 rebases onto it.
- The Reviewer reviews while CI is still running: the verdict states CI status at review time; a failing CI result means CHANGES REQUESTED.
- A PR spanning two issues: the reviewer flags scope (R18a).
- `gh` lacks the `project` permission: the status command fails with a message telling the owner to run `gh auth refresh -s project`.

## Decisions

1. **Board scope:** one personal board across all projects (R5).
2. **Reviewer channel:** the Reviewer's own tool session, following its role profile (R23).
3. **Worktree location:** beside the repository, `../<repo>.worktrees/<branch>` (R10).
4. **Worker after the PR:** waits for CI and fixes failures, with a cap of two attempts (R14).

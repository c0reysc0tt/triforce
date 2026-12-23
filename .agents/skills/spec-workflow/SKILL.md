---
name: spec-workflow
description: Enforce a structured requirements -> design -> tasks specification lifecycle and track approved work as GitHub issues on the Triforce board.
---

# Spec-Driven Development Workflow

When asked to plan or specify a feature, execute these three phases sequentially and pause for the Owner's confirmation after each phase:

1. **Phase 1 — Requirements (`specs/<slug>/requirements.md`)**
   - Write user stories and acceptance criteria using EARS syntax (`WHEN <trigger> THE SYSTEM SHALL <response>`).
   - Number every criterion (`R1`, `R2`, …). Keep numbers stable once issues reference them; retire a number instead of reusing it.
   - Define explicit non-goals and edge cases. An edge case that defines behaviour cites the criterion it follows (`… (R2)`) or becomes a numbered criterion; it never adds or changes behaviour on its own.
   - Before pausing, work each edge case through the criteria with a concrete input and fix any contradiction. Then probe each criterion as a reviewer would (unusual input formats, empty, missing or duplicate data, files the Owner already has, partial failure and retries, concurrent use, sandbox limits) and add what you find as edge cases with their expected behaviour.

2. **Phase 2 — Technical Design (`specs/<slug>/design.md`)**
   - Document architecture, data models, API contracts, file changes, and testing strategy.
   - Reference existing codebase patterns.
   - Before pausing, check every design decision (commands, formats, limits) against the criteria; the design may narrow how a criterion is met, never what it requires.

3. **Phase 3 — Task Breakdown & Backlog (`specs/<slug>/tasks.md` + GitHub issues)**
   - Break implementation into small, atomic tasks, each naming the criteria it serves.
   - After approval, push the spec to the default branch, group the tasks into PR-sized issues in the format in the Planner profile, each listing the edge cases its code meets, and set each to Ready with `scripts/triforce status <n> Ready`.
   - Work that produces no code (research, an audit, a go/no-go decision) is a gate issue: state the question, the evidence required and the outcome words (for example `CERTIFIED` / `NOT CERTIFIED`), and apply the `gate` label. The Worker never picks up a `gate` issue. The Owner starts it by naming the Planner or the Reviewer, for example "you're the Planner, start issue <n>".

The slug is lowercase letters, digits and hyphens; it becomes part of each branch name (`feat/<issue>-<slug>`).

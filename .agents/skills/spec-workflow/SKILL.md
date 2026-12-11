---
name: spec-workflow
description: Enforce a structured requirements -> design -> tasks specification lifecycle and sync tasks to GitHub Issues.
---

# Spec-Driven Development Workflow

When asked to plan or specify a feature, execute these three phases sequentially and pause for user confirmation after each phase:

1. **Phase 1 — Requirements (`specs/<slug>/requirements.md`)**
   - Write user stories and acceptance criteria using EARS syntax (`WHEN <trigger> THE SYSTEM SHALL <response>`).
   - Define explicit non-goals and edge cases.

2. **Phase 2 — Technical Design (`specs/<slug>/design.md`)**
   - Document architecture, data models, API contracts, file changes, and testing strategy.
   - Reference existing codebase patterns.

3. **Phase 3 — Task Breakdown & Backlog (`specs/<slug>/tasks.md` + GitHub Issues)**
   - Break implementation into small, atomic tasks.
   - Create a parent GitHub Issue (and sub-issues if needed) using `gh issue create`, linking the `specs/<slug>/` path in the issue body.

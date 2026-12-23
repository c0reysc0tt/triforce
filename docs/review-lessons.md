# Review lessons

Each lesson is a principle and a self-check. The Worker runs every self-check before opening or updating a pull request. The Planner keeps this list short and general.

## Fail closed

Validation, error handling and conditional skips default to rejection. Only conditions positively identified as safe may pass.

Self-check: Remove the happy-path input. Does the code reject?

## Cross-check related values

When two fields describe the same fact (a hash and its content, a request and its result), assert that they agree, not just that each is valid.

Self-check: For each pair of related values, does a test fail when they disagree?

## Test data must exercise the real constraint

Placeholder data that passes the check means the check is incomplete. Every validation rule gets one positive and one negative test.

Self-check: Would the negative test still fail if the check were removed? Does the positive test use data the real rule would accept?

## Stale async results

When an async operation can be invalidated, discard stale results, prevent overlapping runs, and test the race.

Self-check: If a later request, cancel or teardown can make an earlier result stale, does the code drop that result, and does a test cover the race?

## Docs match the code

Every claim in comments, docs and the pull request body matches what the code does at this commit. Partial work says it is partial.

Self-check: Pick each claim in the comments, docs and pull request body. Does the code at this commit do what the claim says?

## Never destroy what Git can't give back

Uncommitted, untracked or ignored files and unpushed commits stay in place unless the Owner asks for their removal by name.

Self-check: Before a remove, reset, clean, overwrite or force, does the code stop when any of those exist?

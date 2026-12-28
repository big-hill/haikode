---
status: accepted
date: 2026-12-28
decision: Assign exclusive project files to parallel workers within a single turn
---

# Parallel file ownership

## Context and problem

Several agents may prepare edits from the same version of a file. A lock
around the final write alone cannot prevent a later full rewrite from
discarding another worker's work. The user also needs a single undo point
when a worker fails or the turn is interrupted.

## Alternatives considered

Read-only delegation leaves all implementation with the coordinator.
Separate Git worktrees require a Git checkout and introduce merge and
cleanup steps. Serializing entire tasks prevents independent edits from
overlapping.

## Decision

A coordinator may submit one batch of independent tasks per turn. It
assigns each worker a disjoint set of resolved project file paths before
any worker starts. Empty assignments are read-only. Workers use the same
file tools and permissions as the coordinator, narrowed to those paths.
Shell execution and nested delegation remain with the coordinator.

Before a worker writes, the turn controller commits the original to the
session's existing snapshot table under a lock. A failed snapshot blocks
that write. Workers track their reads independently. After all workers
stop, the coordinator keeps the earliest original for each path, invalidates
stale reads, accounts for usage and persists the transcript. Permissions
that need user input are serialized.

## Rationale

Disjoint assignments rule out stale sibling writes even for files that
do not exist yet. Reusing the file tools preserves diff previews and
the parent policy. Early snapshots allow undo after process death. The
sequence stays fixed until the coordinator appends messages, so the usual
turn checkpoint covers all workers without a schema change.

## Consequences

The queue limits concurrent requests. Each worker can still incur multiple
billable requests. Writes are immediately visible and stopping a batch
leaves completed changes available for review or undo. External editors
and other sessions do not participate in this assignment protocol.

## Reversal conditions

Use serial work for overlapping edits. Reconsider isolated workspaces
if independent builds or conflicting edits become a requirement. Parallel
delegation can be disabled without a session migration.

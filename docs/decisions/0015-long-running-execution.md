# 0015 — Long-running execution safeguards

- Status: accepted
- Date: 2026-11-27

## Context

Agent runs can occupy a worker for up to `limits.max_wall_clock_seconds` (30 minutes by
default). Two execution paths made that unsafe in long-lived replicas:

- The in-memory session store enforced its 10,000-entry cap with plain LRU eviction. Under
  job and idempotency churn it could evict a live `in_flight` claim, allowing a second run
  for the same idempotency key.
- The store's expiry heap kept one record per write. Repeated updates of the same job left
  stale records until their original expiry, so memory grew with write volume rather than
  with live entries.
- The in-process specialist client used the fan-out timeout only to stop waiting. The
  specialist thread continued with its normal, longer wall-clock budget.

## Decision

- `MemorySessionStore` never evicts an entry whose state is `in_flight`. The entry bound is
  soft while claims are active; non-claim entries are still evicted in LRU order, and the
  entry being written is retained.
- The expiry heap is rebuilt when it grows beyond `max(64, 2 * live entries)`.
- `InProcessSpecialistClient` gives each specialist the fan-out timeout as a monotonic run
  deadline. `runtime.with_run_deadline` caps the configured wall-clock budget at that
  deadline, so the specialist stops starting new model turns when the fan-out gives up.
- A background job that cannot persist its running or final state is logged, attempts to
  record `failed`, and releases its in-flight claim. A failure to persist the completed
  result for replay is logged; the claim is left to expire rather than allowing a duplicate
  run.
- Job and claim TTLs are derived at start-up from `limits.max_wall_clock_seconds` plus a
  ten-minute grace, with the original one-hour minimum. A configured run longer than one
  hour therefore cannot outlive its own job record or claim.

These changes do not add a durable queue or resumable agent memory. A pod restart still
loses a running job. The changes make the existing in-process and shared-store paths safe
for the configured single-run lifetime.

## Consequences

- A live claim can no longer be lost to local capacity eviction. Redis remains required for
  claims shared across replicas.
- Long-lived replicas no longer accumulate one stale heap record per job transition.
- A configured run longer than one hour keeps its job and claim for the whole run. Raising
  `limits.max_wall_clock_seconds` by hot reload does not change TTLs until restart; restart
  after raising the ceiling.
- A timed-out in-process specialist stops at the next agent boundary. A model call or tool
  already blocking cannot be preempted; its thread ends when that call returns.
- Store outages degrade a job to `failed` or an expiring claim, not a stuck claim or a
  background-task exception.

The implementation is in `_common/session.py`, `_common/runtime.py`,
`michael/inprocess.py` and `server.py`.

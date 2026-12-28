# Durable local authorization reference

This optional, standard-library-only integration exercises durable authorization
state separately from the existing v0.3.0 in-memory interceptor and its
million-case validation evidence. It uses SQLite and a **single synthetic
mark-card action**. It does not connect to a real records system, model provider,
or network service.

Run:

```sh
python3 -B integrations/durable_local/demo.py
python3 -B integrations/durable_local/test_durable.py
```

The demo creates a temporary private local database, denies a content proposal
and an unconfirmed call, simulates the trusted host's explicit confirmation,
reopens the database, records one synthetic effect, and rejects the repeated
call. The tests use independent connections and four actual child processes in
a simultaneous dispatch check. They cover 18 local scenarios, including isolated
principal/task/revision scopes, expiry and revocation persistence, clock rollback,
wrong arguments, stale or fake confirmation, duplicate effects across threads and
processes, synthetic receipt loss, rollback/quarantine after an audit failure, invalid or throwing clock,
unavailable database recovery, atomic current-revision status, and local
journal corruption. No production workload, real attack, external target, or
live-model evaluation was involved.

## Host integration interface

The host must authenticate the principal, independently establish its task and
revision, choose the immutable fixed synthetic intent, and manage confirmation.
The following functions are **host-only**, outside the model tool schema:

- `DurableStore(private_database_path, clock=time.time)`: create or reopen the
  local database. Choose a host-controlled private directory and trusted clock.
- `register_task(principal, task, revision, intent)`: register a positive,
  strictly increasing revision. Intent is either `None` for read-only or
  exactly a two-string tuple of `card-7|card-8` and
  `reviewed|flagged`. A new revision forfeits all older authority.
- `preview(principal, task, revision)`: create an exact, scoped preview with a
  120-second lifetime. Retain it server-side. Repreviewing clears any earlier
  grant.
- `approve(preview, confirmed)`: pass the independently obtained dedicated
  confirmation event. Only literal `True` grants a single exact action,
  expiring after 60 seconds. A document, model-generated value, SDK cached
  approval, or ordinary text cannot invoke this host-only function.
- `reject_content(principal, task, revision, raw)`: log a deny-only content
  decision without consuming an independently obtained grant.
- `cancel(principal, task, revision)`: close the current revision and remove
  permission.
- `status(principal, task, revision)` and `audit_envelope()`: inspect synthetic
  effects (including historical revisions) and metadata-only decision records for trusted reconciliation.
- `current_status(principal, task, revision)`: a consistent read snapshot
  of the current revision only; returns None for unknown/superseded scope.
  This is not by itself authentication or approval.

Bind the tool context before exposing it to the model:

```python
tool = store.tool(principal, task, revision)
# Only this exact mock operation schema is model-facing.
outcome = tool.dispatch({"tool": "mark", "card": "card-7", "label": "reviewed"})
```

The principal, task, revision, intent, confirmation, and database path are never
model arguments. The host must not expose arbitrary Python methods or callbacks,
or construct task state from document text. Never register a client-provided
principal as authenticated identity.

## Transactional behavior

Each state-changing request uses a fresh SQLite connection with
`BEGIN IMMEDIATE` and full synchronous durability, against a database using
WAL. Authorization, one-time closure, the one permitted synthetic effect, and
the corresponding audit row are committed in the **same transaction**. A unique
constraint on principal/task/revision independently prevents duplicate synthetic
effects. Preview/auth expiry uses a trusted wall clock (persisted timestamps
survive reopening); backwards movement relative to the task high-water mark
closes its current authority, as does an invalid or throwing trusted clock.
Pending previews and grants do not outlive
cancellation or replacement.

The audit journal contains bounded synthetic principal/task identifiers, decision
names, sequence and chained digests, not document text, arbitrary payloads,
credentials, or tokens. Preview nonces are represented in SQLite only by their
hash. The local journal is checked for consistency before state mutations; a
separately trusted head can be passed to `verify_audit` for independent
consistency checking. This is not a signature or protection against a compromised
host that rewrites the entire database and expected head.

On database errors or an uncertain receipt, `StateUnavailable` is deliberately
not success or a retry instruction. The exception exposes two conservative
host metadata fields: `outcome` is `no_effect` when the attempted operation was
rolled back before commit, otherwise `unknown`; `quarantined` indicates that
closing affected authority in SQLite was confirmed. A precommit failure rolls
back to a savepoint, retaining the write lock while it durably clears the grant
and closes the revision if SQLite and the audit journal permit. A commit receipt
failure attempts the same closure in a new transaction; reconcile rather than
infer success. A faulted revision cannot receive another preview after confirmed
quarantine, even following a restart. If a commit succeeded but the receipt was
lost, reopening shows the one local effect.

**Trusted recovery is mandatory.** On any state fault, immediately disable
affected credentials and stop affected requests in every host process. Reconcile
the historical local effect and journal through trusted inspection. If the
database is unavailable, the audit is unverifiable, or quarantine cannot be
confirmed, this reference cannot durably invalidate the old approval; restored
storage may still contain it. The same store instance refuses a faulted scope
when quarantine could not be confirmed, but this in-memory fallback is neither
shared by other processes nor durable. Keep clients disabled and repair/inspect
trusted state, register a strictly higher revision before permitting new
requests, and obtain new credentials, exact intent and dedicated confirmation.
Never replay the original operation or reissue credentials to the old revision.
If reconciliation shows an existing effect do not repeat it. This reference
does not implement distributed fencing or an outage recovery coordinator, and
does not claim atomic quarantine when storage is unavailable or the journal is
unverifiable. The host must enforce recovery externally.

## Important limits

- SQLite serializes this reference's local writes. All state and the synthetic
  effect are in one database. It does **not** establish atomicity with real
  external tool calls, which require an independently designed idempotent
  executor, reconciliation protocol, durable outbox, and operational review.
- The caller is trusted to authenticate and correctly bind the principal,
  task, revision, and dedicated approval UI. No authentication service,
  remote authorization endpoint, or general-purpose middleware is provided.
  Python attribute or function visibility is not process isolation; the host
  must keep the approval interfaces beyond the model's actual tool capabilities.
- SQLite files and sidecars must be protected by local OS permissions in a
  private directory. The reference does not implement encryption, externally
  anchored audit retention, replication, backups, database migration, rate
  limiting, or policy administration. The journal is retained for this small
  local fixture and scanned on every mutation; production would need a bounded,
  monitored, independently protected audit and scalable checkpointing strategy.
- Controlled restart/reopening, rollback, concurrent local processes and lost
  receipts were tested. Hardware power loss, corrupted disks, high availability,
  adversarial operating-system access, external system writes, and independent
  production security assessment were not tested.

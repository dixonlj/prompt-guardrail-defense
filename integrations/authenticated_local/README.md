# Authenticated local tool boundary

This **disposable reference**, not a production authentication service, exercises
the installed Guardrail Defense v0.3.1 interceptor through actual HTTP
requests, with an optional sibling SQLite authorization store. It binds an
agent-facing tool invocation to the host's already-authenticated synthetic
principal, task and immutable revision. The one possible effect is appending
a synthetic card label. It never contacts a real tool, user record, external
target, or public network listener.

## Reproduce

From the repository root, use Python 3.11+ (tested on 3.12). The root included
wheel is the only dependency for the in-memory path; the durable reference
uses standard-library SQLite.

```sh
python3 -m venv .venv-local-boundary
.venv-local-boundary/bin/python -m pip install --no-index --no-deps wheels/prompt_guardrail_defense-0.3.1-py3-none-any.whl
.venv-local-boundary/bin/python integrations/authenticated_local/demo.py
.venv-local-boundary/bin/python integrations/authenticated_local/demo.py --durable
.venv-local-boundary/bin/python integrations/authenticated_local/verify.py
```

Both executable demos start a temporary HTTP server on IPv4 loopback
**127.0.0.1 only**, using a random available port, drive the actual request
path, capture a real in-memory or SQLite mock effect, and shut down. The
durable demonstration creates its store in a private temporary directory and
removes it on completion. No credentials or real secrets are printed. The
verification runner prints machine-readable JSON and fails on any test error,
failure or skip. [The captured evidence](evidence.json) records the installed
version and exact per-test outcomes.

## Boundary and authorization model

- Authentication is possession of a high-entropy 32-byte ephemeral local
  bearer issued by the trusted host to the local tool-runner adapter. The host
  creates exactly one session with a bounded synthetic principal, task and
  revision. The server stores a token digest, not the raw credential. The
  bearer is never passed to the model and expires after 900 seconds; its
  validity is separate from the authorization grant.
- The HTTP surface has exactly three routes: scoped mock-effect invocation,
  document-proposal denial, and read-only own-task status. No HTTP client can
  create/revise a task, preview, approve, cancel, choose an arbitrary principal,
  or revoke a credential. Intent and a separate explicit confirmation are
  supplied by trusted in-process host methods, never by model text or HTTP
  fields. The bundled fixture simulates this separate confirmation control.
- The local tool runner must supply the credential for the host-bound task.
  HTTP input is limited to the exact fixed tool and mock card/label schema;
  there is no client-supplied authority, "approved" flag, callback, arbitrary
  tool, or arbitrary resource identifier. A bearer by itself yields
  `hold_approval` for an unapproved exact operation. Content proposals always
  take the denial-only path and cannot consume permission.
- Core consent remains independent: a host preview is live for 120 seconds,
  confirmation grants a 60-second single-use exact mock operation, and the
  core independently verifies final arguments, consumes the grant once, and
  records the mock effect. Host cancel revokes the grant; host disconnect
  also removes the bearer. The old bearer cannot access the new revision.
- Invalid or ambiguous HTTP framing, wrong local origin/host, oversize input,
  duplicate JSON fields, non-standard constants or non-exact schema are
  rejected **at the transport**, before a tool call. These lexical/framing
  mistakes need not consume a grant and are not claimed as core audit events.
  A well-formed but changed mock action reaches the guarded final-invocation
  check, which rejects it and clears the existing grant.
- The adapter checks the bearer before reading the body and again before
  dispatch. Session mapping and local revision changes are serialized in the
  boundary. The optional SQLite path also checks the authoritative current
  revision, including when another trusted store owner has advanced it;
  effects are checked again transactionally by the durable store. Its global
  multi-principal audit is **host-only**, not returned over HTTP. Status
  returns only the authenticated task's own current effects.
- State, credential-clock or internal failure quarantines the affected
  bearer: generic HTTP 503, no automatic retry, and no further client access
  or host preview/confirmation for that credential. Its old bearer fails
  after recovery. Trusted status reconciles the synthetic effect; the host
  must explicitly advance the revision and authorize any new action. A
  durable `deny_clock` also invalidates the bearer. The commit-ack-loss
  fixture verifies that a persisted mock effect is reconciled once rather
  than retried on HTTP failure.

The durable path requires an explicit trusted positive revision from the
host, rather than attempting to guess durable task identity or resume
permission after restart. The SQLite mock effect persists across store
reopening, but credentials are process-local and ephemeral; a restarted
boundary cannot resurrect a prior bearer. It requires trusted reconciliation
and a higher revision with a fresh grant. The in-memory path keeps only its
own bounded audit; the durable path uses the sibling store's transactional
local effect and metadata-only global journal.

## Verified scope and unresolved production requirements

45 checks passed against the v0.3.1 wheel and sibling durable reference:
28 in-memory transport and 17 durable transport checks, including the
actual round trip, authentication required, bearer expiry, cross-principal
and task isolation, old revision/preview denial, foreign preview rejection,
separate trusted confirmation, cancellation, expiry, retry and concurrent
duplicate denial, bounded/framing/schema rejection, rollback/clock failures,
external store revision advance, persisted effects, and an injected
synthetic commit-acknowledgement failure requiring reconciliation.

This does **not** verify real user identity, client device legitimacy, OS
isolation, remote authentication, TLS, third-party agent integrations, public
hosting, distributed token/session revocation, rate limiting, or production
business effects. The demo principal is a trusted fixture; possession of a
local bearer is not proof of a real user's identity. An application with an
untrusted process able to call host methods or read its memory is outside the
trust boundary. The SQLite implementation makes the specific local synthetic
effect transactional; it cannot promise exactly-once external effects
without a separate verified side-effect/reconciliation design. The audit
hash chain is consistency evidence relative to an independently retained
trusted head, not a signature or protection against a host rewriting all
state. Do not expose this Python HTTP demo to the internet or use it with real
records. A production deployment needs an independently reviewed identity
and authorization design, durable revocation and credential lifecycle across
workers, protected state, authenticated transport, service hardening,
operational controls, and integration-specific effect reconciliation.

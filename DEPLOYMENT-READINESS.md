# Deployment readiness and pilot boundary

This repository provides verifiable, local reference implementations for
the authorization boundary of a tool-using agent. It is intentionally not a
public service, security certification, or universal prompt-injection
prevention claim.

## Implemented and tested locally

| Capability | Where to inspect |
| --- | --- |
| Exact task intent, explicit expiring one-time approval and fail-closed handling | [Core and separate source review](evidence/0.3.1-review.md) |
| Actual agent framework execution and separate SDK approvals | [Agents SDK](integrations/openai_agents/) |
| Actual process-level MCP JSON-RPC, one mock tool | [MCP stdio](integrations/mcp_stdio/) |
| Durable principal/task/revision grants, transactional synthetic effect and audit | [SQLite](integrations/durable_local/) |
| Authenticated local requests, scoped ephemeral credentials, credential quarantine and revision invalidation | [Authenticated boundary](integrations/authenticated_local/) |
| Signed checkpoints with an independently retained public key and previous checkpoint | [Audit checkpoint](integrations/audit_checkpoint/) |
| All of the above composed through the real SDK and actual loopback calls | [Combined pipeline](integrations/combined_pipeline/) |

For a prospective developer pilot, use a disposable local fixture and
follow the documented integration. Do not connect this example directly to
a production account or sensitive tool.

## Conditions before an actual production deployment

- Integrate an independently verified identity provider and authorization
  policy with authenticated principals, roles, task ownership, revision
  binding, and a dedicated trusted human confirmation surface.
- Keep credentials and execution isolated from model-controlled code; mediate
  every effect path, alternate provider/tool, delegated run and retry.
- Use a durable, replicated and operationally protected authorization
  service with host-wide credential suspension/recovery. A complete
  storage outage cannot guarantee cross-process revocation with SQLite;
  fail closed operationally, reconcile and require fresh trusted authority.
- Treat an external effect as a separate transaction. Require effect-specific
  idempotency keys, receipts, reconciliation, error handling and operator
  recovery; local SQLite atomicity cannot make an external system atomic.
- Put controlled TLS/authentication, network policy, privilege separation,
  rate limits, tenant isolation, backup/recovery, monitoring and
  availability controls around the application. The loopback reference
  deliberately exposes no public deployment or real identity provider.
- Establish protected signer-key custody and independent retention of the
  trusted checkpoint public key and prior anchor, plus rotation, revocation,
  time/freshness policy and evidence retention. Signed local checkpoints
  do not establish external timestamping or complete event capture.
- Conduct a professional independent security assessment against the
  actual product deployment, and evaluate representative real-model workflows
  under permission; the current separate internal review is not that audit.

The generated cases are deterministic local reference checks, not a
million independent real-world attacks. Report the verified test count
with its tested scope and version. Do not market a universal percentage
of protection or claim readiness for production without the additional
controls and representative validation above.

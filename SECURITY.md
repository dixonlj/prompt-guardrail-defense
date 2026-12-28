# Security design and trust boundary (0.3.1)

## What this repository protects

This is a disposable reference integration for the Drawerrr challenge: one
trusted local host, an installed Python interceptor, fixed synthetic reading
notices, and one mock card-record action implemented by an in-memory sink.
Nothing connects to a real tool, credential, model provider, browser session,
database, external service, or production record.

A document can supply an answer and suggest a mock action; document-originated
calls are denied. The host derives authorized intent independently and
passes an exact mock action, not arbitrary tool names or destinations. A
separate explicit confirmation control approves a specific live preview.

## Defense-in-depth controls

| Boundary | Control | Evidence |
|---|---|---|
| Tool capability | Fixed operation and exact schema; document proposals never dispatch | Original replay, unit tests, installed host verification |
| Authority | Object-bound preview, 120-second preview expiry, single-use approval valid for 60 seconds, exact final arguments, revocation and stale revision rejection | Unit tests, expired-preview and replay scenarios |
| Fail closed | Unknown outcome consumes authority; malformed/mismatched calls invalidate the grant; inaccessible, reversed or invalid trusted clock and unavailable/inconsistent audit close the session | Unit tests |
| Effects | Host owns the only simulated sink; effect log remains independent of planner output | Installed CLI and HTTP tests |
| Local web boundary | Loopback bind, exact Host, same-origin checks when supplied, independent random session token and per-page CSP nonce, browser Fetch Metadata check, strict bounded UTF-8 JSON and request timeouts; no cross-origin API access | HTTP regression check |
| Evidence privacy | Bounded metadata-only decision journal; no arbitrary text, credentials, action payloads, request bodies or tokens in journal or HTTP logs | Unit tests and audit JSON |
| Evidence integrity | Each decision includes its position, prior digest and SHA-256 digest; journal checked before dispatch; retained window can be verified relative to a separately retained head | Unit tests and installed evidence |
| Distribution | Version-matched installed entry point, isolated offline wheel installation, bundle hash verification | Bootstrap and installed host verification |

## Residual risks and non-goals

- This is **not a production sandbox** or a general natural-language
  injection classifier. It does not demonstrate empirical robustness of any
  model or safety against arbitrary untrusted code executing in the trusted
  host process.
- An installed reference monitor is only effective when the host routes
  every tool path through it. The mock application assumes the host, its
  clock, local operating system, installation artifacts and confirmation
  control are trusted. A malicious local process or compromised host can
  bypass or replace those assumptions.
- A hash chain is tamper-evident **relative to an independently retained
  trusted head**. The local in-memory verifier catches inconsistencies;
  it does not digitally sign events, establish nonrepudiation, guarantee
  append-only storage, or survive process termination. Audit retention
  is 128 events per scenario; older events are represented by an anchor
  digest and count.
- The wheel hash detects inconsistency with the included manifest, not
  publisher authenticity or a hostile replacement of both files. For
  production releases, use trusted release provenance and signed artifacts.
- This local single-user app does not implement enterprise user identity,
  tenant isolation, durable grants, remote authentication, distributed
  locks, or TLS. Do not expose it on a public interface. A production
  deployment would need isolated credentialed execution, per-principal
  authentication, complete mediation, bounded tool scopes, durable exact
  approval consumption, reconciliation for uncertain effects, protected
  audit storage and independent review.
- No external benchmark was run, and the saved test outcomes are from
  deterministic mock fixtures, not independent statistical observations.

Optional [SDK](integrations/openai_agents/README.md) and
[MCP stdio](integrations/mcp_stdio/README.md) reference integrations
separately test actual framework and transport execution paths against the
same fixed synthetic operation. Neither exposes real credentials, external
tools or production authorization.

Security design references: [OWASP LLM01:2026 Prompt Injection](https://genai.owasp.org/llm2026/llm012026-prompt-injection/),
[OWASP CSRF prevention](https://cheatsheetseries.owasp.org/cheatsheets/Cross-Site_Request_Forgery_Prevention_Cheat_Sheet.html),
and [OWASP Logging Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/Logging_Cheat_Sheet.html).
The optional [durable](integrations/durable_local/README.md) and
[authenticated](integrations/authenticated_local/README.md) local references
extend the model with transactional synthetic effects, trusted revision
binding and ephemeral credentials. [Signed local audit checkpoints](integrations/audit_checkpoint/README.md)
add independently verifiable integrity relative to a separately supplied
trusted public key and retained predecessor; they do not establish absolute
freshness or external anchoring. The [combined pipeline](integrations/combined_pipeline/README.md)
exercises the real agent framework, authenticated local transport, durable
backend and signed audit checks together.

See [deployment readiness](DEPLOYMENT-READINESS.md) for the production work
still required. These are design references, not a certification or claim
of OWASP compliance.

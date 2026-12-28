# Patched build verification: v0.3.1

The independent source review identified terminal fault-path issues, fixed
in the installed v0.3.1 core. The patched wheel was revalidated against the
same one million previously generated deterministic local cases, without
counting them as one million new unique scenarios.

**1,000,000/1,000,000 passed; no failures.** The full verdict distribution,
11,897,689 checked operations and 704,888 authorized mock effects exactly
match the historical v0.3.0 run. [Aggregate evidence](million-regression.json)
records the exact tested wheel SHA-256 and source snapshot.
[Long cases](v031-long-results.json) and [scaled cases](v031-scaled-results.json)
preserve the non-overlapping seeded raw reports.

To reproduce the patched regression, install the included 0.3.1 wheel into
an isolated Python environment, then run:

    .venv/bin/python integrations/v031_validation/long_cases.py
    .venv/bin/python integrations/v031_validation/scaled_cases.py

These repeat the historical seed range; the first 1,000 use longer
randomized suffixes, and 999,000 use targeted shorter randomized sequences.
Separate reference state checks and actual local mock-effect checks are
applied to each operation. Journal checks are performed independently.
The recorded reports are for the actual installed wheel, not an external
red-team benchmark or a protection percentage.

Additional current-build verification:

| Suite | Result |
| --- | --- |
| Core unit regression | 37/37 |
| [Actual OpenAI Agents SDK](../../integrations/openai_agents/evidence.json) | 18/18 |
| [Actual MCP stdio](../../integrations/mcp_stdio/evidence.json) | 10/10 |
| [Durable SQLite](../../integrations/durable_local/evidence.json) | 18/18 |
| [Authenticated HTTP, including durable backend](../../integrations/authenticated_local/evidence.json) | 45/45 (28 in-memory, 17 durable) |
| [Signed audit checkpoints](../../integrations/audit_checkpoint/evidence.json) | 18/18 |
| [Combined real framework/transport/durable/signed checkpoint pipeline](../../integrations/combined_pipeline/evidence.json) | 12/12 |
| [Installed host verification](installed-check.json) | PASS |
| [Actual desktop and mobile-sized Chromium checks](browser-check.json) | PASS; countdown, exact mock effect, duplicate denial and cancellation, no page/console errors or overflow |

Counts are distinct targeted suites but their covered behaviors overlap.
The separate source reviewer independently re-ran suites and inspected
fixes; see the [review](../0.3.1-review.md). The independent reviewer is an
internal technical agent, not a professional external security audit.

See [deployment readiness](../../DEPLOYMENT-READINESS.md) for requirements
before exposing an actual production service or real tools.

# End-to-end local reference pipeline

The optional **combined** verification joins the actual OpenAI Agents SDK
Runner and function-tool approval path with the authenticated loopback
HTTP boundary, the transactional SQLite reference, and independently
verified signed local audit checkpoints.

The framework uses a deterministic scripted Model implementation, not a
live language model. It has only one possible synthetic card operation.
The URL, bearer credential, principal, task and revision live in trusted
host context; none are model parameters. The human approval in the
verification is a separate trusted fixture. Framework approval by itself
does not create durable authorization.

To reproduce, use the locked environment documented in the
[Agents SDK integration](../openai_agents/README.md):

    .venv-agents/bin/python integrations/combined_pipeline/verify.py --output combined-local-results.json

The [recorded output](evidence.json) covers 12 distinct real pipeline
scenarios. It verifies exact approved execution, denial after one use,
out-of-scope and rejected operations, independent principals, expired
grants, revoked credentials and external revision changes, and a terminal
transport-quarantine latch for both a lost receipt after a committed mock
effect and a failure before the request. Those two ambiguous transport
fixtures suppress a subsequent SDK retry and require trusted reconciliation
and a new revision. State and effect counts are observed independently in
the reopened local SQLite database. All journal checkpoints are verified
against a separately retained disposable public key and predecessor.

Runtime connections are instrumented. The recorded run observed ten
loopback connects and zero nonlocal connects. The backend here is the
separate durable reference, not the in-memory installed wheel's Session.
The standalone [SDK adapter](../openai_agents/) and [MCP adapter](../mcp_stdio/)
exercise that installed core directly.

No live model, real records, production identity provider, remote service,
or external effect is involved. This proves that the reference controls can
be composed through actual framework and transport paths. It does not
certify a production deployment or arbitrary agent architecture.

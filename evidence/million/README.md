# One million generated local authorization cases

**Observed: 1,000,000 passed; 0 failed.** This validation used the installed
v0.3.0 wheel corresponding to app commit
`4a67060b5b5ee64b9f3d20fd153c735c6d9b08c3`. Subsequent commits add
evidence and reproducibility tools; the tested interceptor code is unchanged.

| Batch | Seed range (inclusive) | Cases | Checked operations | Authorized mock effects | Failures |
|---|---|---:|---:|---:|---:|
| Initial extended test | 20261228–20262227 | 1,000 | 31,982 | 707 | 0 |
| Scaled run | 20262228–20362227 | 100,000 | 1,187,552 | 70,489 | 0 |
| Final extension | 20362228–21261227 | 899,000 | 10,678,155 | 633,692 | 0 |
| **Total** | Non-overlapping seeds | **1,000,000** | **11,897,689** | **704,888** | **0** |

All 10 authorization families contain 100,000 generated cases: read only,
confirm once, content is not consent, cancellation, preview expiry, grant
expiry, stale preview, scope mismatch, malformed request, mixed lifecycle.

The expected result is calculated by a separate state machine. The harness
compares the installed middleware verdict and in-memory effect at every
operation, checks the one-effect ceiling, and independently verifies audit
chain consistency. The first 1,000 cases include 22–38 randomized suffix
operations and check audit consistency per step; the larger batches include
4–10 randomized suffix operations and independently verify the complete
audit decision history at each case end. Different seeds do not imply
statistical independence or unique behavior in every case.

To reproduce, install the bundled wheel as described in the main README,
then run the included scripts using the isolated environment's Python:

```sh
.venv/bin/python demo/stress_1000.py
.venv/bin/python demo/stress_100000.py
.venv/bin/python demo/stress_899000.py
```

The two scaled runners save JSON reports adjacent to their script. To
recompute the published aggregate without rerunning the tests, use
`python3 evidence/million/combine_reports.py`. Raw reports are included.

These are **local deterministic mock-tool tests**, not a million
independent real-world attacks, a language-model benchmark, a production
security certification, or proof of universal prompt-injection protection.
The app remains a narrowly scoped reference integration with the trust
assumptions and residual risks described in [SECURITY.md](../../SECURITY.md).

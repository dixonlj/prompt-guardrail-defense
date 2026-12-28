# Installed interceptor evidence — version 0.3.0

Verified on Python 3.12.16 using a fresh isolated environment. The package was
built as a wheel, installed without dependencies or a package index, and loaded
by an independent host **outside the source checkout** via installed
distribution metadata.

| Check | Observed outcome |
| --- | --- |
| Original replay and gate tests | 16/16 passed; checked-in replay evidence unchanged |
| Interceptor unit tests | 7/7 passed |
| Cybersecurity hardening regression tests | 8/8 passed |
| Installed host integration (`--verify`) | PASS; denied document proposal, held unconfirmed mock effect, exactly one explicitly confirmed effect, stale/expired preview denied, canceled and retried actions denied |
| Local HTTP integration (`http_check.py`) | PASS; verifies local origin/session/Fetch Metadata, bounded strict JSON, exact schema, stale and repeated confirmation rejection, and real mock-effect log |
| Front-end script on live local API (`ui_check.mjs`) | PASS; DOM stub checks room answers, control state, audit and mock-effect counter |
| Audit integrity | PASS; verifies bounded rolling hash chain, detects local inconsistency before dispatch, confirms unknown sink outcome remains closed |
| Actual Chromium browser visual check | PASS; desktop 1440x1000 and phone-sized 390x844 layouts, all mock effects and retry controls checked; zero page/desktop console errors and no horizontal overflow. [Browser report](visual-browser-check.json) |
| Additional generated local validation | 1,000/1,000 deterministic randomized cases against an independent authorization-state reference; 31,982 middleware operations and 707 authorized mock effects, with no unauthorized effects. [Stress report](stress-1000-results.json) |

The [machine-readable installed-check evidence](installed-check.json) contains
actual decisions, journal digests and mock effects from the installed build.
The build environment's absolute package directory was omitted. The saved
chains can be checked for internal consistency using
`demo/verify_evidence.py` after installation. The [original replay
results](results.json) are separate and unchanged. Neither is a live model
or external benchmark. See [SECURITY.md](../SECURITY.md) for trust assumptions
and residual risk, particularly the distinction between a locally consistent
hash chain and an externally authenticated audit log.

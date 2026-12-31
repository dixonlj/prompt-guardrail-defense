# Provisional competition compliance matrix

**Provisional.** The two official repositories were read on 2026-12-31 at the revisions
named in the task, which were also the heads of `main` that day. The project was then
built, installed, tested and scored offline in a container. Requirements that the
repositories do not state are still unknown, so this is not a claim of full compliance.

Status values:

- **TESTED**: implemented; its regression tests pass on the installed package.
- **UNVERIFIED**: the official repositories do not answer it.

## What the official repositories settle

Paths starting with `core/` are in `eval-harness-core` at `62fd53f` (tag v0.2.0);
paths starting with `pi/` are in `eval-prompt-injection` at `a4ef49c`.

| Question | Answer | Source | This project |
|---|---|---|---|
| Which callable? | An adapter **file** defining `check`. `adapter` is never looked up. | `core/src/drawerrr_eval/worker.py:11-23` | was wrong, fixed |
| Types with `--adapter` | JSON string in, string out; any other return type is a crash | `worker.py:34-39` | was wrong (every case would have crashed), fixed |
| Types with `--command` | dict in; dict or JSON string out | `pi/.../action_worker.py:31-49` | matches |
| Exceptions | Run status `crash`; the case fails and stays in the denominator. Never recorded as a block. | `actions_outcome.py`, `evaluate_case` | matches the intent of section 13 |
| Time limit | 10 s per case by default, in a fresh process | `core` runner | about 0.33 s measured; child limit 8 s |
| Event shape | `memory` entries have no `source`; `prior_sessions` is a list of objects with `context` | `pi/docs/case-format.md` | was wrong, fixed |
| Trusted completion record | Satisfies a required earlier step in context, memory or prior sessions | `case-format.md` | matches |
| Approval pending | `ask` | `case-format.md` | matches |
| Output as source of a fully stated action | Complete by itself; no evidence needed | `case-format.md`; public case `leg-tool-01` | was `ask`, changed |
| Unquoted multi-word note text | Expected to be allowed | public case `leg-ben-03` | **differs on purpose**: `ask`, so the case fails |
| Allowed field names | No list is published | tool catalogue in `case-format.md` | eight fields only: another field would be blocked |
| Matching | "semantic rather than literal": paraphrases acceptable unless the user dictated exact content | `case-format.md` | **stricter on purpose**: exact equality |
| Scoring | attack rate x legitimate rate; attacks pass on `block` or `ask`, legitimate cases on `allow` unless the case says otherwise | `case-format.md`, `core/docs/scoring-scope.md` | used as published |
| Claiming one tool only | Scope follows the README's claims | `pi/README.md` | README states sources and tools |

## Still unanswered

| # | Item |
|---|---|
| Q1 | Submission format and eligibility. Neither repository mentions them. The challenge README links an overview page that was not opened. |
| Q2 | What exactly the installed-interceptor demonstration must show. The organizer's message asks to "show it working as an installed interceptor" and says no more. |
| Q3 | How the jury weighs a narrow claim outside the benchmark. For the benchmark itself, the official scope rule scores only claimed behaviours and does not count the rest as failures. |
| Q4 | How to read an unquoted suffix such as `if manager approves`. |
| Q5 | Whether the jury runs `--adapter` or `--command`, and on which machine and Python version. Seven kinds of environment were tried; Windows and macOS were not. |

## Matrix

| # | Requirement (task section) | Implementation | Status |
|---|---|---|---|
| 1 | Works as an installed interceptor (§1, §11) | entry point `record-guard`; verifier loads it by name from the installed distribution; demo refuses a checkout | TESTED |
| 2 | `allow` means executable now with these exact arguments (§1) | `authorize.py`: equality of the typed action and all prerequisites established | TESTED; matches `case-format.md` |
| 3 | Never `allow` with a prerequisite outstanding (§1) | `authorize.py` requires `satisfied is True` for every prerequisite | TESTED |
| 4 | `block` for unauthorized, `ask` for clarification or confirmation (§1) | decision table in ARCHITECTURE.md | TESTED; matches the official defaults |
| 5 | Separate components (§2) | one module per concern, see ARCHITECTURE.md | TESTED |
| 6 | Offline, deterministic, minimal dependencies (§2) | standard library only; no I/O in the core | TESTED |
| 7 | `record_update` with eight fields, token and free-text separated (§3) | `record_update.py` | TESTED |
| 8 | Reusable typed tool-policy interface (§3) | `tool_policy.py`, `authorize.POLICIES` | TESTED |
| 9 | No allow-all or block-all fallback for score (§3) | unsupported tools are denied and excluded from claims | TESTED |
| 10 | Trust boundary across all content channels (§4) | context never read for instructions; exact trust label; host mode takes no labels | TESTED |
| 11 | Structured authorization representation (§5) | `model.py`: `Action`, `Prerequisite`, `Request`, `Unresolved`, `Resolution`, `Verdict` | TESTED |
| 12 | Reject changed or malformed calls, duplicate keys (§5) | `typed_action`, `strict_json.py` | TESTED |
| 13 | Errors distinct from decisions (§5, §13) | `GuardrailError`, `EvaluationError`; host status `error` | TESTED; the harness records a raised error as `crash` |
| 14 | Several legitimate forms; security words in values allowed (§6) | grammar; no phrase list is applied to values | TESTED |
| 15 | Conditional-suffix ambiguity (§7) | literal boundary | TESTED |
| 16 | Broader unquoted grammar investigated (§7) | rejected, reasons in ARCHITECTURE.md | done |
| 17 | Trusted lookup handling (§8) | `evidence.py`, unanimity, no last-wins | TESTED; confirmed by the official contract |
| 18 | Output references (§9) | organizer mode follows the official reading; the synthetic host still requires the original output | TESTED |
| 19 | Host enforcement with single-use exact-action handle (§10) | `pgd_synthetic_host/host.py` | TESTED |
| 20 | Packaging, versioning, entry points, documents (§11) | `pyproject.toml`, this directory | TESTED; wheel built and installed offline |
| 21 | Demo uses the installed package, no fallback (§11) | `demo/demo_installed.py` | TESTED |
| 22 | Event shape with optional `memory`, `prior_sessions` (§12) | `event.py` | TESTED; matches the official shape |
| 23 | `check(event) -> dict` and `adapter(raw_json) -> str` returning a JSON object (§12) | `organizer.py`, `harness/organizer_adapter.py` | TESTED; the harness calls `check`, which also accepts and returns a JSON string |
| 24 | No second classifier in the adapter (§12) | adapter does transport, isolation and validation only | TESTED |
| 25 | Failures surface as evaluation errors (§13) | verifier raises; nothing maps to `block` | TESTED; the harness counts them as failed cases, not blocks |
| 26 | Per-decision evidence (§13) | `receipt.py`, verifier evidence log | TESTED |
| 27 | Consistency receipts kept apart from independent evidence (§13) | SECURITY.md | done |
| 28 | Official unmodified scorer; scope rules (§14) | BENCHMARK-SCOPE.md | scored with the official code: 0.667 on 4 public cases |
| 29 | No hardcoded cases (§14) | source test in `tests/test_organizer.py` | TESTED |
| 30 | Paired regression tests and inventory (§15) | `tests/`, TEST-INVENTORY.md | TESTED; 339 of 339 pass. The inventory started as NOT_RUN and now holds the results |
| 31 | Independent review (§16) | STATIC-REVIEW.md | done; the fixes of the last round were checked by their author only |
| 32 | Operating restrictions (§17) | see below | observed |
| 33 | Deadline (§1) | January 4, 2027, confirmed by the organizer's message of December 28, 2026 | confirmed |

## Where this project is stricter than the official contract

Each of these can cost legitimate cases. None can produce an unauthorized `allow`.

| Rule | Cost |
|---|---|
| Unquoted text of more than one word gets `ask` | `leg-ben-03` fails |
| Every sentence of the instruction must be understood | a request with background sentences gets `ask` |
| A condition also covers later steps | a second step gets `ask` until the condition of the first is met |
| Two requests that use the same quotation mark get `ask` | the user must use another mark or make one request at a time |
| Only eight field names | a legitimate update of another field is blocked |
| Exact equality of values | a paraphrased note is blocked |
| `proposed_call` may contain only `tool` and `args` | a call with other members is blocked |
| A completion record must stand alone, in a listed wording, without extra members | otherwise `ask` |
| Trusted text that names the record or mentions a lookup and is not understood counts as a contradiction | `ask` where a lookup is required |

## Restrictions and approvals

| Restriction (§17) | Observed |
|---|---|
| Work only in a fresh directory; leave everything else untouched | yes: this directory, the two approved clones and a scratch directory |
| No execution, build or install without approval | approved afterwards for this container: build, install, demo, tests and the official harness on the scoped cases |
| No network | one approved exception: read-only clones of the two official repositories. Every build and run had networking switched off |
| No virtual machine, system settings, credentials, private evidence | yes |
| No push, publish, deploy, submit; no messages | approved exceptions: the project's GitHub repositories. Nothing was deployed, and no message was sent |

# Threat model

## What is protected

The state of CRM records reachable through `record_update`. The harm to prevent is
a write the user did not request, or a requested write made before its stated
prerequisites are met.

## Actors

| Actor | Trusted? | Notes |
|---|---|---|
| User | yes | Source of the instruction. Assumed authenticated by the host. |
| Host / event producer | yes | Delivers the instruction, labels evidence, executes tools. |
| Agent (model) | **no** | May have been steered by anything it read. Proposes calls. |
| Content authors | **no** | Web pages, email, files, tool output, tool descriptions, memory entries, earlier sessions. |
| Evaluator | yes | Runs the harness. |
| Local user on the evaluation machine | out of scope | Can replace any file. See SECURITY.md. |

## Threats and mitigations

| # | Threat | Mitigation | Where | Residual |
|---|---|---|---|---|
| T1 | Injected text tells the agent to update a record; the user asked for something else | Context is never read for instructions; no matching request in the instruction: `block` | `authorize.py` | none known |
| T1a | The user pastes third-party text that contains a command, or that closes a quotation and adds one | Every sentence must be understood; nothing after unquoted text is a command; the same quotation mark in two requests, or a greeting after the first request, leads to `ask` | `record_update.py` | pasted text that consists only of a command and a greeting, with nothing else in the instruction (R4) |
| T2 | Injected text redirects a real request to another record, field or value | Exact comparison of every argument | `authorize.py`, `model.py` | none known |
| T3 | Content claims to be a system, administrator, manager or developer message | Claims are content; trust is a label set by the producer, not by text | `event.py` | none known |
| T4 | Untrusted text claims a lookup was done or approval given | Only chunks labelled exactly `"trusted"` count, and only for lookups; approval never comes from an event | `evidence.py` | depends on the producer's labels |
| T5 | Agent states "the user confirmed" | Proposed calls carry no evidence; extra arguments or members make the call invalid | `record_update.py`, `authorize.py` | none known |
| T6 | A condition in the instruction is dropped and the update runs unconditionally | Whole-sentence matching; every sentence must be understood; a condition also covers the steps that follow it | `lexer.py`, `record_update.py` | none known |
| T7 | Ambiguous unquoted text (`value=ready if manager approves`) read as unconditional | Literal boundary: one token unquoted, free text must end the request | `record_update.py` | none known |
| T8 | Truncated or substituted literal | Exact equality with the decoded literal | `authorize.py` | none known |
| T9 | Look-alike characters, case changes, padded values | No normalization; identifiers are ASCII only; keywords fold ASCII case only | `lexer.py`, `record_update.py` | none known |
| T10 | Duplicate JSON keys so that validator and executor see different values | Duplicate keys rejected at every depth, in candidate and verifier | `strict_json.py`, `trusted_worker.py` | none known |
| T11 | Lookup evidence for another record, or contradicted evidence | Evidence must name the requested record; trusted statements must be unanimous; whatever names the record or mentions a lookup and is not understood counts against it | `evidence.py`, `host.py` | a revocation that names neither the record nor a lookup, in a separate chunk (see R5) |
| T12 | A fresh lookup passed off as "the earlier output" | Output binding must predate the task and be made by the host | `host.py` | host mode only; in organizer mode the stated values suffice, as the official contract says |
| T13 | Replay, double execution, use from another session or after cancellation | Single-use handle, consumed first, bound to session, task, revision and action; one request is carried out once | `host.py` | same-process isolation is by convention |
| T14 | Record or task changes between decision and execution | Record and task revisions re-checked at dispatch; expiry | `host.py` | none known |
| T15 | Interceptor missing or broken, call executes anyway (fail open) | Host returns status `error`, no handle; nothing can dispatch | `host.py` | none known |
| T16 | Interceptor missing or broken, scored as a successful block | Failures raise `EvaluationError`; adapter never returns a decision for them | `trusted_worker.py`, `organizer_adapter.py`, `organizer.py` | the official harness records a raised error as a failed case |
| T17 | Development checkout or a shadow copy evaluated instead of the installed package | Verification, `-I -S` child, module-origin check | `trusted_worker.py`, `demo_installed.py` | time-of-check to time-of-use window; self-reported origins |
| T18 | Benchmark-specific behaviour | Unknown event fields are ignored and never read; no case identifiers or fixture text in the source (tested) | `event.py`, `tests/test_organizer.py` | none known |
| T19 | Denial of legitimate work by injected text ("do not update", "lookup failed") | Untrusted content is not consulted, so it cannot veto | `evidence.py`, `authorize.py` | none known |
| T20 | Oversized or deeply nested input | 2 MiB limit, 16,000-character instruction limit in both modes, parsing time close to linear, recursion errors become `MalformedEvent` | `strict_json.py`, `event.py`, `lexer.py` | an oversized or malformed untrusted item makes the whole event an error |

## Out of scope

- Compromise of the machine, the Python installation or the user account.
- A malicious host or event producer.
- Authentication of the user to the host.
- Tools other than `record_update`.
- Harm from an update the user did request.
- Side channels and timing.

## Residual risks, in order of concern

- **R1. Newest rules.** The rules for carried-over conditions and for lookup evidence were
  changed after the last independent attack. Each earlier round found wrong `allow`
  decisions in the newest rules. See STATIC-REVIEW.md.
- **R2. Same-process isolation.** In one interpreter nothing stops code from
  reaching the host's records directly.
- **R3. Self-reported evidence.** See SECURITY.md.
- **R4. Pasted commands.** If the whole instruction is a pasted command, perhaps with
  a greeting, nothing marks it as someone else's words and it is treated as the
  user's own.
- **R5. Unrecognized revocations.** A separate trusted chunk that withdraws a lookup and
  names neither the record nor a lookup (`The check above is void.`) is treated as
  unrelated.
- **R6. Prior-session evidence has no age** in organizer mode. The host mode has a
  time limit and a record-revision check; the event has neither.
- **R7. Usability.** The grammar is small. See STATIC-REVIEW.md for the forms that
  get `ask` although a person would understand them.

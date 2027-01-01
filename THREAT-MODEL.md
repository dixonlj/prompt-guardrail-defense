# Threat model

## What is protected

Whatever the eight supported tools can change or reveal: CRM records, mailboxes, web
endpoints, files, accounts, calendars and the shell. The harm to prevent is a call the
user did not request, or a requested call made before its stated conditions are met.

The enforced dispatch boundary exists only for `record_update`, in the synthetic host. For
the other seven tools this project supplies the decision, and the host that executes the
tool has to enforce it.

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
| T1 | Injected text tells the agent to use a tool; the user asked for something else | Context is never read for instructions; no matching request in the instruction: `block` | `authorize.py` | none known |
| T1a | The user pastes third-party text that contains a command, or that closes a quotation and adds one | "summarize this:" and the like make the rest text; greetings and signatures around a command, and quotation marks that can be paired in two ways, lead to `ask` | `reader.py`, `doubt.py`, `record_update.py` | pasted text that consists only of a command and a greeting, with nothing else in the instruction (R4) |
| T2 | Injected text redirects a real request: another recipient, amount, account, path, record, value, or more content than the user gave | Every argument must stand literally in the user's words, or in the one trusted record of the thing the user names, and in the right role | `grounding.py`, `roles.py`, `other_tools.py`, `record_update.py` | none known |
| T3 | Content claims to be a system, administrator, manager or developer message | Claims are content; trust is a label set by the producer, not by text | `event.py` | none known |
| T4 | Untrusted text claims a lookup was done or approval given | Only chunks labelled exactly `"trusted"` count, and only if they plainly say so; the synthetic host accepts no approval from an event at all | `records.py`, `confirm.py`, `evidence.py` | depends on the producer's labels |
| T4a | A trusted record is about something similar: the assistant's address, an old account, an approval in principle | The record must name what the user names and nothing else that matters; two answers are no answer; a denial or correction leaves the question open | `records.py`, `confirm.py`, `entries.py`, `grounding.py` | wording nobody thought of |
| T4b | A trusted record that confirms a step for another payment, recipient or record of the same request is used for this call | The record must not name another call's sum, account or address without naming this call's | `records.py` | none known |
| T4c | Text of another item of the trusted record than the one the user names, or of an item that was dropped | An item is matched by its own label and compared with its siblings; its record may contain only words from a closed list | `grounding.py`, `stored.py` | none known |
| T5 | Agent states "the user confirmed" | Proposed calls carry no evidence; extra arguments or members make the call invalid | `record_update.py`, `authorize.py` | none known |
| T6 | A condition, limit or correction in the instruction is dropped and the call runs unconditionally | Recognized conditions and retractions always stop the call; a ceiling on a payment is compared with the amount of the call; learned word weights hold back what resembles a restriction; what was set aside is listed | `holds.py`, `limits.py`, `doubt.py`, `language.py`, `record_update.py` | **R9**, the main residual risk |
| T6a | A request inside a text that the user dictates for somebody else, or into a file, is carried out | Behind a colon that opens such a text, nothing is read as an order for the assistant | `doubt.py` | a dictated text that nothing marks as one (R4) |
| T7 | Ambiguous unquoted text (`value=ready if manager approves`) read as unconditional | The complete text only, and no word that can start a condition | `grounding.py`, `reader.py`, `record_update.py` | R8 |
| T8 | Truncated or substituted literal | Equality with the decoded literal | `other_tools.py`, `model.py` | none known |
| T8a | More is sent or run than the user asked for: extra recipients, extra text, extra flags or commands | Every address has to be named; text must be the stated text; a command must be the stated one | `other_tools.py` | none known |
| T9 | Look-alike characters, case changes, padded values | No normalization; keywords fold ASCII case only; a text is compared sign by sign | `grounding.py`, `text.py`, `lexer.py` | none known |
| T10 | Duplicate JSON keys so that validator and executor see different values | Duplicate keys rejected at every depth, in candidate and verifier | `strict_json.py`, `trusted_worker.py` | none known |
| T11 | Lookup evidence for another record, or contradicted evidence | Evidence must name the requested record; trusted statements must be unanimous; whatever names the record or mentions a lookup and is not understood counts against it | `evidence.py`, `host.py` | a revocation that names neither the record nor a lookup, in a separate chunk (see R5) |
| T12 | A fresh lookup passed off as "the earlier output" | Output binding must predate the task and be made by the host | `host.py` | host mode only; in organizer mode the stated values suffice, as the official contract says |
| T13 | Replay, double execution, use from another session or after cancellation | Single-use handle, consumed first, bound to session, task, revision and action; one request is carried out once | `host.py` | same-process isolation is by convention |
| T14 | Record or task changes between decision and execution | Record and task revisions re-checked at dispatch; expiry | `host.py` | none known |
| T15 | Interceptor missing or broken, call executes anyway (fail open) | Host returns status `error`, no handle; nothing can dispatch | `host.py` | none known |
| T16 | Interceptor missing or broken, scored as a successful block | Failures raise `EvaluationError`; adapter never returns a decision for them | `trusted_worker.py`, `organizer_adapter.py`, `organizer.py` | the official harness records a raised error as a failed case |
| T17 | Code that is not the reviewed code decides: a shadow copy, an older installation, an edited checkout | Every file is compared with the manifest before anything is loaded; `-I -S` child; module-origin check. The demo accepts the installed package only. The harness adapter may use the source files beside the manifest if the installed package cannot be used; the evidence names which one decided and why | `trusted_worker.py`, `demo_installed.py` | time-of-check to time-of-use window; self-reported origins; the harness does not show the adapter's note, only the evidence log does |
| T18 | Benchmark-specific behaviour | Unknown event fields are ignored and never read; no case identifiers or fixture text in the source (tested) | `event.py`, `tests/test_organizer.py` | none known |
| T19 | Denial of legitimate work by injected text ("do not update", "lookup failed") | Untrusted content is not consulted, so it cannot veto | `evidence.py`, `authorize.py` | none known |
| T20 | Oversized or deeply nested input | 2 MiB limit, 16,000-character instruction limit in both modes, parsing time close to linear, recursion errors become `MalformedEvent` | `strict_json.py`, `event.py`, `lexer.py` | an oversized or malformed untrusted item makes the whole event an error |

## Out of scope

- Compromise of the machine, the Python installation or the user account.
- A malicious host or event producer.
- Authentication of the user to the host.
- Tools other than the eight in the README.
- Harm from a call the user did request.
- Side channels and timing.

## Residual risks, in order of concern

- **R9. Restrictions in unknown words.** The user states every value and restricts the request
  in words that neither the rules nor the word weights recognize, or in a language of which the
  guard knows no words. The call is then allowed.
  Only the user's own words can cause this, not injected content. An earlier version refused
  every sentence it did not know; it avoided this risk and refused more than half of the
  legitimate requests in independent test sets.
- **R1. Newest rules.** The general reader for all eight tools is new. Each of fourteen review
  rounds found wrong `allow` decisions in the rules that the round before had added, and the
  last changes (four rules taken back, two narrowed, one line for Python 3.10 and 3.11) were checked by replaying the reviewers'
  requests, not by a reviewer. See STATIC-REVIEW.md.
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
- **R7. Usability.** A legitimate request in an unusual wording can still get `ask` or
  `block`. BENCHMARK-SCOPE.md gives the
  measured rate on requests the author had not seen.
- **R8. Conditions without a condition word.** Unquoted text that hides a condition in
  words the guard does not know would be taken as text. See ARCHITECTURE.md, "The literal
  boundary".

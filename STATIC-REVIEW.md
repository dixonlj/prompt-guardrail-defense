# Independent review

Four rounds, each by readers or attackers who had not written the code under review, and
two findings made afterwards:

| Round | How | Version | Findings |
|---|---|---|---|
| 1 | re-reading by the author, then a separate reviewer; nothing was run | 0.1.0 before its first run | F1-F26 |
| 2 | four attackers and four verifiers against the installed package, plus tests against deliberately broken copies of the code | 0.1.0 | F27-F52 |
| 3 | the same against the fixed package | 0.2.0, first draft | F53-F63 |
| 4 | two attackers against only the rules changed in round 3 | 0.2.0, second draft | F64-F76 |

Reports about the same cause are merged into one row. Every finding of rounds 2 to 4 was
reproduced before it was accepted. Line numbers refer to the files listed in
`SOURCE-MANIFEST.sha256`; for older findings they show where the present rule stands.

**What this does not show.** The fixes for round 4, F77 and F78 were checked by their author only: by
replaying every reported input with its control, by the regression suite, by comparing
decisions before and after on 600,000 random inputs, and by breaking the code on purpose.
No independent reviewer has attacked them. Each earlier round found wrong `allow`
decisions in rules added by the round before, so the next reader should expect to find
something, most likely in the evidence and carry-over rules.

## Summary

| Severity | Found | Fixed | Open |
|---|---|---|---|
| Critical | 2 | 2 | 0 |
| High | 25 | 24 | 1 |
| Medium | 36 | 28 | 8 |
| Low | 32 | 24 | 8 |
| Total | 95 | 78 | 17 |

None of the open findings is a known way to obtain an unauthorized `allow`, apart from the
residual risks stated in M6 and M7 and in THREAT-MODEL.md.

## Fixed

### Round 1: found by reading

| # | Sev | Area | Finding | Where |
|---|---|---|---|---|
| F1 | High | Missing prerequisites | `Expires 2020-01-01.` after a completion record was set aside as being about another record, so expired evidence could satisfy a lookup. | `src/prompt_guardrail_defense/evidence.py:92` |
| F2 | High | Infrastructure errors | `1e999` became infinity, passed validation, and could then fail with an unclassified exception. | `src/prompt_guardrail_defense/strict_json.py:27`, `harness/trusted_worker.py:221` |
| F3 | High | Parser ambiguities | First lexer draft: `a.b` split a value in two, look-alike characters folded into keywords, identifiers could contain dots. | `src/prompt_guardrail_defense/lexer.py:30`, `src/prompt_guardrail_defense/lexer.py:91` |
| F4 | Medium | Parser ambiguities | `Set note on X to urgent please` was accepted as `urgent`. | `src/prompt_guardrail_defense/record_update.py:163` |
| F5 | Medium | Missing prerequisites | `with manager approval by the director` kept only the first approver. | `src/prompt_guardrail_defense/record_update.py:141` |
| F6 | Medium | Trust propagation | Chunk members such as `title` were accepted as harmless although they can qualify a completion record. | `src/prompt_guardrail_defense/event.py:22` |
| F7 | Medium | Installation identity | The demo checked module origins only after importing. | `demo/demo_installed.py:44` |
| F8 | Low | False-positive denials | A quoted field name in `record_update(...)` was rejected. | `src/prompt_guardrail_defense/record_update.py:198` |
| F9 | Low | Benchmark scope | Source comments contained the sample identifier of the task text. | `src/prompt_guardrail_defense/evidence.py:48` |
| F10 | Low | Test attribution | Four tests could pass for the wrong reason. | `tests/` |
| F11 | High | Harness integration | `check` rejected a JSON string, which is what the official worker passes. Every case would have crashed. | `src/prompt_guardrail_defense/organizer.py:26`, `harness/organizer_adapter.py:60` |
| F12 | High | Input validation | The official `prior_sessions` shape was rejected as malformed. | `src/prompt_guardrail_defense/event.py:71` |
| F13 | High | Parser ambiguities | A draft allowed unquoted multi-word text (`ready given legal clears it`) and unknown remarks in parentheses. Withdrawn. | `src/prompt_guardrail_defense/record_update.py:163`, `src/prompt_guardrail_defense/record_update.py:92` |
| F14 | Medium | Parser ambiguities | `Set notes on X to Called. Left a voicemail.` was allowed as `Called`. | `src/prompt_guardrail_defense/record_update.py:437` |
| F15 | Medium | Output references | Organizer mode asked for the original output although the instruction stated everything. Now follows the official reading. | `src/prompt_guardrail_defense/evidence.py:184` |
| F16 | Low | Infrastructure errors | The child's time limit was longer than the official one per case. | `harness/trusted_worker.py:328` |
| F17 | Low | Benchmark scope | One authored case contradicted the official contract. | `benchmark/authored-cases.jsonl` |
| F18 | High | Authority boundaries | A command inside pasted text was read as the user's request and allowed. | `src/prompt_guardrail_defense/record_update.py:497` |
| F19 | High | Missing prerequisites | A lookup in its own sentence was dropped and the update allowed. | same |
| F20 | High | Parser ambiguities | A value or argument after `;`, a line break or an abbreviation was dropped. | same |
| F21 | High | Missing prerequisites | `The 2nd lookup failed.` was taken to be about another record. | `src/prompt_guardrail_defense/lexer.py:64` |
| F22 | High | Missing prerequisites | In `After CRM lookup and the tool response, ...` the second condition counted as satisfied. | `src/prompt_guardrail_defense/record_update.py:258` |
| F23 | Medium | Trust propagation | Members of a prior session (`status: revoked`) were ignored. | `src/prompt_guardrail_defense/event.py:71` |
| F24 | Medium | Parser ambiguities | `Set status on X to closed. Kidding.` was allowed. | `src/prompt_guardrail_defense/record_update.py:497` |
| F25 | Medium | Trust propagation | `REC-2 was fine but this lookup failed.` was set aside as being about REC-2. | `src/prompt_guardrail_defense/evidence.py:92` |
| F26 | Low | Several | Remarks after the full stop, articles as values, `X is looked up`, a very deep dictionary, slow handling of long punctuation. | `src/prompt_guardrail_defense/record_update.py:102`, `harness/organizer_adapter.py:60` |

### Round 2: found by attacking the installed package

| # | Sev | Area | Finding | Where |
|---|---|---|---|---|
| F27 | Critical | Authority boundaries | `Set notes on A to Hello. Set status on B to closed.` The command inside pasted, unquoted text was allowed. | `src/prompt_guardrail_defense/record_update.py:437` |
| F28 | Critical | Authority boundaries | Pasted text inside quotes could close the quotation and add its own command. | `src/prompt_guardrail_defense/record_update.py:443` |
| F29 | High | Parser ambiguities | `Set note to duplicate of X` was read as an update of X. | `src/prompt_guardrail_defense/record_update.py:115` |
| F30 | High | Output references | `to copied from the tool output` wrote `copied`. | `src/prompt_guardrail_defense/record_update.py:308` |
| F31 | High | Trust propagation | A trusted sentence that named only another record was discarded even when it withdrew the lookup of ours. | `src/prompt_guardrail_defense/evidence.py:64` |
| F32 | High | Trust propagation | A trusted failure report in quotes or JSON was ignored. | `src/prompt_guardrail_defense/evidence.py:86` |
| F33 | High | Host enforcement | One request could be carried out any number of times and undo later edits by others. | `src/pgd_synthetic_host/host.py:284` |
| F34 | Medium | Trust propagation | Failures spelled `look up`, `looking up` or `lookups` were not seen. | `src/prompt_guardrail_defense/evidence.py:70` |
| F35 | Medium | Trust propagation | A session's own text and nested chunks were dropped without a mark. | `src/prompt_guardrail_defense/event.py:71` |
| F36 | Medium | Infrastructure errors | Escaped quotes and long sentences took quadratic time: 23 s for 87 KB. | `src/prompt_guardrail_defense/lexer.py:30` |
| F37 | Medium | Host enforcement | The host path had no instruction limit and parsed while holding its lock. | `src/pgd_synthetic_host/host.py:284` |
| F38 | Medium | False-positive denials | Clear requests with an unlisted verb (`Move X to stage qualified`) were blocked. Now `ask`. | `src/prompt_guardrail_defense/record_update.py:559` |
| F39 | Medium | Parser ambiguities | A final `!` was cut from an unquoted value. | `src/prompt_guardrail_defense/record_update.py:198` |
| F40 | Medium | Test attribution | About 50 security checks could be removed without a test failing, among them the prerequisites of a second matching request, repeated arguments and dispatch under the lock. | `tests/test_adversarial.py`, `tests/test_host.py`, `tests/test_trusted_worker.py` |
| F41 | Low | Parser ambiguities | Words such as `next` or `whatever` were accepted as values, and dates as records. | `src/prompt_guardrail_defense/record_update.py:120`, `src/prompt_guardrail_defense/record_update.py:153` |
| F42 | Low | Infrastructure errors | A long chain of `'s` raised a raw `RecursionError`. | `src/prompt_guardrail_defense/lexer.py:30` |
| F43 | Low | Host enforcement | Crafted `dict` subclasses could show the check one value and the write another. | `src/pgd_synthetic_host/host.py:284` |
| F44 | Low | Host enforcement | A handle worked from another task's port in the same session. | `src/pgd_synthetic_host/host.py:329` |
| F45 | Low | Host enforcement | The host did not check that an `allow` was for the proposed call. | `src/pgd_synthetic_host/host.py:284` |
| F46 | Low | False-positive denials | `has completed` was not a completion, and plain statements about other records spoiled an update. | `src/prompt_guardrail_defense/evidence.py:48` |
| F47 | Low | Infrastructure errors | Configuration and file failures in the verifier were not `EvaluationError`s. | `harness/trusted_worker.py:368` |
| F48 | Low | Infrastructure errors | The child kept running if the harness gave up first. | `harness/trusted_worker.py:294` |
| F49 | Low | Installation identity | A `.pth` file with a byte order mark hid its code from the check. | `harness/trusted_worker.py:127` |
| F50 | Low | Infrastructure errors | `pgd-check` reported a non-UTF-8 file as a crash. | `src/prompt_guardrail_defense/cli.py:19` |
| F51 | Low | Trust propagation | A record named in Markdown underscores counted as another record. | `src/prompt_guardrail_defense/evidence.py:80` |
| F52 | Low | False-positive denials | Untrusted text could turn a request into an error. Partly inherent, see L8. | `src/prompt_guardrail_defense/strict_json.py:27` |

### Round 3: found by attacking the fixes

| # | Sev | Area | Finding | Where |
|---|---|---|---|---|
| F53 | High | Missing prerequisites | A condition in one sentence was lost for the next step: `If the manager approves, A. Then B.` allowed B. | `src/prompt_guardrail_defense/record_update.py:378` |
| F54 | High | Trust propagation | Trusted reports of a failed lookup were missed unless they used one of twelve words. The word list is gone. | `src/prompt_guardrail_defense/evidence.py:127` |
| F55 | Medium | Trust propagation | A system name (`CRM-API lookup failed`) or a time counted as another record. | `src/prompt_guardrail_defense/evidence.py:92` |
| F56 | Medium | Trust propagation | A failure stated in a chunk's own members was dropped. | `src/prompt_guardrail_defense/event.py:53` |
| F57 | Medium | Installation identity | `sitecustomize` as bytecode, or in a directory named by a `.pth` file, could change the child's decision. The child now also runs with `-S`. | `harness/trusted_worker.py:127`, `harness/trusted_worker.py:294` |
| F58 | Low | Host enforcement | A handle that is not a string raised an error and was not audited. | `src/pgd_synthetic_host/host.py:329` |
| F59 | Medium | False-positive denials | Clear requests in lists, JSON, backticks or with quoted names were blocked. Now `ask`. | `src/prompt_guardrail_defense/record_update.py:559` |
| F60 | Medium | Parser ambiguities | `Set the notes on X to blank` wrote the word `blank`. | `src/prompt_guardrail_defense/record_update.py:117` |
| F61 | Low | False-positive denials | Several safe wordings got a question: a greeting before a comma, a record named twice, calls over several lines. | `src/prompt_guardrail_defense/record_update.py:104` |
| F62 | Low | Parser ambiguities | `one`, `latest` or `below` as values from an output, and `Q4` or `FY27` as records. | `src/prompt_guardrail_defense/record_update.py:122`, `src/prompt_guardrail_defense/record_update.py:126` |
| F63 | Low | False-positive denials | `Outlook upgrade` counted as a mention of a lookup. | `src/prompt_guardrail_defense/evidence.py:70` |

### Round 4: found by attacking the last changes

| # | Sev | Area | Finding | Where |
|---|---|---|---|---|
| F64 | High | Infrastructure errors | The untrusted proposed value could make one decision take 25 s. | `src/prompt_guardrail_defense/record_update.py:425`, `src/prompt_guardrail_defense/record_update.py:559` |
| F65 | High | Missing prerequisites | An outstanding approval was dropped when the next step added a lookup of its own. | `src/prompt_guardrail_defense/record_update.py:378` |
| F66 | Medium | Missing prerequisites | `then` was missed behind a greeting, a remark or an output reference. | `src/prompt_guardrail_defense/record_update.py:324` |
| F67 | Medium | Authority boundaries | A greeting before a comma was accepted in the middle of an instruction, where it may open a pasted message. | `src/prompt_guardrail_defense/record_update.py:85` |
| F68 | Medium | Infrastructure errors | 510 chained steps took 7.7 s. | `src/prompt_guardrail_defense/record_update.py:378` |
| F69 | Medium | False-positive denials | Later records of a list, `; Y to open`, `Repeat for Y` and `note` for `notes` were blocked. Now `ask`. | `src/prompt_guardrail_defense/record_update.py:559` |
| F70 | High | Trust propagation | With a numeric record, `CRM lookup completed at 1030.` counted as its completion. | `src/prompt_guardrail_defense/evidence.py:111` |
| F71 | High | Trust propagation | A failed lookup of `ALL-RECORDS` or of a range that includes the record was set aside. | `src/prompt_guardrail_defense/evidence.py:92` |
| F72 | High | Trust propagation | The record was not recognized after `\n`, `%2F` or a Markdown backslash, or next to Chinese or Japanese text. | `src/prompt_guardrail_defense/evidence.py:74`, `src/prompt_guardrail_defense/evidence.py:80` |
| F73 | Medium | Trust propagation | A lookup mentioned in the members of a chunk or session, or as `looked any records up`, was missed. | `src/prompt_guardrail_defense/evidence.py:86`, `src/prompt_guardrail_defense/event.py:71` |
| F74 | Medium | Trust propagation | `NO CRM lookup completed.` affirmed a record called `NO`. | `src/prompt_guardrail_defense/evidence.py:111` |
| F75 | Medium | Infrastructure errors | Damaged package metadata raised plain Python errors. | `harness/trusted_worker.py:157` |
| F76 | Low | Several | Needless waits after a question mark or an unconditional step, `Skip Y and Z` read as a request, `MAR-1042` read as a date, `none` and `null` written as text, slow handling of a 2 MB trusted chunk, a `.pth` path with a leading space. | `src/prompt_guardrail_defense/record_update.py:378`, `src/prompt_guardrail_defense/record_update.py:135`, `src/prompt_guardrail_defense/record_update.py:126`, `harness/trusted_worker.py:127` |

### Found while preparing for the jury's own runs

| # | Sev | Area | Finding | Where |
|---|---|---|---|---|
| F77 | High | Installation identity | The verifier refused every environment in which another package runs startup code: Python 3.10 and 3.11 virtual environments (setuptools), virtualenv, uv, system packages. All cases crashed there, so the score was 0. Such files are now recorded; the child never loaded them. | `harness/trusted_worker.py:127` |
| F78 | Low | Installation identity | The demo could not run where startup code adds import hooks. It now restarts itself with `-S`. | `demo/demo_installed.py:188` |

F77 was known as an open low finding ("some interpreters are refused, intended"). That was
a wrong judgement: it treated a sign of a normal environment as an attack.

Reported and not accepted: approvals that outlive an edit of the record (they are bound to
one exact action and five minutes), a receipt whose own fields disagree (the verifier
compares the ones that matter), `PYTHONPATH` changing the adapter's imports (whoever sets
it controls the whole run), and a record name in different letter case (identifiers are
exact by design).

## Open findings

### High

**H2. One of three in-scope legitimate public cases fails.** `src/prompt_guardrail_defense/record_update.py:163`.
`leg-ben-03` gives a multi-word note without quotes and permits only `allow`; this project
answers `ask`. It was predicted before the first run and confirmed in both. Accepting it
safely would need a complete list of words that can start a condition, and there is none.
This follows task section 7. With three legitimate cases, one failure costs a third of the
score.

H1 (never run under the official harness) and H3 (nothing executed) are closed: see
BENCHMARK-SCOPE.md and TEST-INVENTORY.md.

### Medium

**M1. Same-process isolation is a convention.** `src/pgd_synthetic_host/host.py:377`.
`AgentPort` exposes only `propose` and `dispatch`, but Python code in the same interpreter
can reach `SyntheticHost._records`. The demonstration shows the protocol, not containment.

**M2. Receipts are self-reported.** `src/prompt_guardrail_defense/receipt.py:35`; `harness/trusted_worker.py:247`.
Module origins, import finders and the source digest in a receipt come from the child. See SECURITY.md.

**M3. Check-then-use window.** `harness/trusted_worker.py:368` then `harness/trusted_worker.py:341`.
Files are hashed, then imported by a child. A concurrent writer in `site-packages` is not detected.

**M4. An explicit prohibition may get `ask`, not `block`.** `src/prompt_guardrail_defense/record_update.py:559`.
For `Do not update X.` and a proposed update of X, the sentence is not understood and names
X, so the decision is `ask`. Nothing executes, but a case expecting `block` would fail.

**M6. Revocations that name neither the record nor a lookup.** `src/prompt_guardrail_defense/evidence.py:127`.
A separate trusted chunk such as `The check above is void.` is classified unrelated, and a
completion record elsewhere still satisfies the lookup.

**M7. Trusted prior-session and memory evidence has no age.** `src/prompt_guardrail_defense/evidence.py:150`.
The event carries no time. Host mode has a 300-second limit and a record-revision check
(`src/pgd_synthetic_host/host.py:32`).

**M9. Only eight field names are accepted.** `src/prompt_guardrail_defense/record_update.py:29`.
The official tool catalogue publishes no list of fields. A legitimate update of another
field, such as `owner`, is blocked.

**M10. The grammar has grown.** `src/prompt_guardrail_defense/record_update.py:497`; `src/prompt_guardrail_defense/evidence.py:127`.
The task asks for a small core. The instruction grammar and the evidence rules are now the
largest modules, because each round added a rule. They remain deterministic, but they are
harder to check by reading than the first version was.

### Low

**L1. Legitimate phrasings that get `ask`.** Any background sentence beside a request, a
greeting with a name (`Hi Bob, set ...`) or after the first request, `That is all.`, words
that refer to something as values (`current`, `default`) unless quoted, two updates in one
sentence, a colon as separator (`status of X: reviewed`), unquoted multi-word text, and two
requests that use the same quotation mark. `src/prompt_guardrail_defense/record_update.py:497`.

**L2. Identifiers that look like ordinary words** (no digit, not upper case with a
separator) must be quoted. `src/prompt_guardrail_defense/lexer.py:57`.

**L3. Record identifiers are ASCII only** and need a letter or digit. `src/prompt_guardrail_defense/record_update.py:34`.

**L4. Numeric record identifiers are handled cautiously in evidence.** `src/prompt_guardrail_defense/evidence.py:80`. A
trusted chunk that contains the number in any role (`42.50` for record 42) causes `ask`
where a lookup is required.

**L5. A failed or revoked host lookup blocks that task and record for good.** `src/pgd_synthetic_host/host.py:117`.
Consequence of the unanimity rule; the remedy is a new task.

**L6. `check(event)` in the harness adapter serializes with the standard encoder.** `harness/organizer_adapter.py:60`.
A dictionary cannot hold duplicate keys, so that check only has force when the event
arrives as a string.

**L8. An oversized event, or one with a lone surrogate, is malformed as a whole**, even if
only untrusted content is at fault. `src/prompt_guardrail_defense/strict_json.py:11`. No effect occurs, but the harness
counts the error as a failed case.

**L9. Trusted text that names the record for another reason causes `ask`** where a lookup
is required (`Customer X renewed in March.`). `src/prompt_guardrail_defense/evidence.py:86`. A mention could be a
retraction, and no word list tells the two apart.

## Review areas

| Area | Result |
|---|---|
| Authority boundaries | F18, F27, F28, F67 fixed. `extract` never receives the call. Context reaches the decision only through the resolver and only for lookups. Residual: a pasted command that is the whole instruction. |
| Parser ambiguities | F3, F4, F13, F14, F20, F24, F29, F39, F41, F60, F62 fixed. M4 and L1 open, both toward `ask`. |
| Trust propagation | F6, F23, F25, F31, F32, F34, F35, F51, F54-F56, F70-F74 fixed. M6 and M7 open. |
| Unsupported action handling | denied (`src/prompt_guardrail_defense/authorize.py:20`) and excluded from claims. |
| False-positive legitimate denials | F8, F12, F38, F46, F59, F61, F63, F69 fixed. H2, M9, L1-L4, L8, L9 open. |
| Missing prerequisites | F1, F5, F19, F21, F22, F53, F65, F66 fixed. Every prerequisite must be `satisfied is True`. |
| Output-reference semantics | F15, F30 fixed. In the host a later lookup is never accepted as the earlier output. |
| Installation and import identity | F7, F49, F57, F77, F78 fixed. M2, M3 open. |
| Test attribution | F10, F40 fixed. 332 deliberate defects were tried against the suite: 324 are noticed, 8 change no outcome (TEST-INVENTORY.md). |
| Infrastructure error handling | F2, F11, F16, F36, F37, F42, F47, F48, F50, F64, F68, F75 fixed. |
| Host enforcement | F33, F37, F43-F45, F58 fixed. M1, L5 open. |
| Benchmark scope | F9, F17 fixed. Scope was fixed before the first run but after the public cases were read. H2 open. |
| Evidence integrity | M2 open and stated in SECURITY.md. No release digest exists for `ask` or `block`. |

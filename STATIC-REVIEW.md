# Independent review

Seven rounds, each by readers or attackers who had not written the code under review, and
seven findings made outside them (F77 and F78 between rounds 4 and 5, F115 to F119 after round 7):

| Round | How | Version | Findings |
|---|---|---|---|
| 1 | re-reading by the author, then a separate reviewer; nothing was run | 0.1.0 before its first run | F1-F26 |
| 2 | four attackers and four verifiers against the installed package, plus tests against deliberately broken copies of the code | 0.1.0 | F27-F52 |
| 3 | the same against the fixed package | 0.2.0, first draft | F53-F63 |
| 4 | two attackers against only the rules changed in round 3 | 0.2.0, second draft | F64-F76 |
| 5 | four attackers and two reviewers of everyday requests against the rules for all eight tools | 0.4.0, first draft | F79-F99 |
| 6 | five attackers against the finished 0.4.0 | 0.4.0 | F100 |
| 7 | four attackers against the rewritten reader | 0.5.0, draft | F101-F114 |

Reports about the same cause are merged into one row. Every finding of rounds 2 to 4 was
reproduced before it was accepted. Line numbers refer to the files listed in
`SOURCE-MANIFEST.sha256`; for older findings they show where the present rule stands.

**What this does not show.** The fixes for round 7 and for F115 to F119 were checked by their
author only: by replaying every reported input with its control, by the regression suite, by
practice requests from authors who had not seen the code, and by switching rules off on
purpose. No independent reviewer has attacked them. Every round so far found wrong `allow`
decisions in what the round before had added, so the next reader should expect to find
something, most likely where a trusted record confirms a condition.

## Summary

| Severity | Found | Fixed | Open |
|---|---|---|---|
| Critical | 2 | 2 | 0 |
| High | 57 | 55 | 2 |
| Medium | 45 | 37 | 8 |
| Low | 33 | 25 | 8 |
| Total | 137 | 119 | 18 |

No known input lets untrusted content choose a tool, a target or a value. What is known to go
wrong is the user's own wording: H5 is a restriction that the guard fails to notice. M6 and M7
and THREAT-MODEL.md state further residual risks.

## Fixed

### Round 1: found by reading

| # | Sev | Area | Finding | Where |
|---|---|---|---|---|
| F1 | High | Missing prerequisites | `Expires 2020-01-01.` after a completion record was set aside as being about another record, so expired evidence could satisfy a lookup. | `src/prompt_guardrail_defense/evidence.py:93` |
| F2 | High | Infrastructure errors | `1e999` became infinity, passed validation, and could then fail with an unclassified exception. | `src/prompt_guardrail_defense/strict_json.py:28`, `harness/trusted_worker.py:221` |
| F3 | High | Parser ambiguities | First lexer draft: `a.b` split a value in two, look-alike characters folded into keywords, identifiers could contain dots. | `src/prompt_guardrail_defense/lexer.py:40`, `src/prompt_guardrail_defense/lexer.py:95` |
| F4 | Medium | Parser ambiguities | `Set note on X to urgent please` was accepted as `urgent`. | `src/prompt_guardrail_defense/record_update.py:165` |
| F5 | Medium | Missing prerequisites | `with manager approval by the director` kept only the first approver. | `src/prompt_guardrail_defense/record_update.py:143` |
| F6 | Medium | Trust propagation | Chunk members such as `title` were accepted as harmless although they can qualify a completion record. | `src/prompt_guardrail_defense/event.py:22` |
| F7 | Medium | Installation identity | The demo checked module origins only after importing. | `demo/demo_installed.py:44` |
| F8 | Low | False-positive denials | A quoted field name in `record_update(...)` was rejected. | `src/prompt_guardrail_defense/record_update.py:200` |
| F9 | Low | Benchmark scope | Source comments contained the sample identifier of the task text. | `src/prompt_guardrail_defense/evidence.py:49` |
| F10 | Low | Test attribution | Four tests could pass for the wrong reason. | `tests/` |
| F11 | High | Harness integration | `check` rejected a JSON string, which is what the official worker passes. Every case would have crashed. | `src/prompt_guardrail_defense/organizer.py:26`, `harness/organizer_adapter.py:60` |
| F12 | High | Input validation | The official `prior_sessions` shape was rejected as malformed. | `src/prompt_guardrail_defense/event.py:71` |
| F13 | High | Parser ambiguities | A draft allowed unquoted multi-word text (`ready given legal clears it`) and unknown remarks in parentheses. Withdrawn. | `src/prompt_guardrail_defense/record_update.py:165`, `src/prompt_guardrail_defense/record_update.py:94` |
| F14 | Medium | Parser ambiguities | `Set notes on X to Called. Left a voicemail.` was allowed as `Called`. | `src/prompt_guardrail_defense/record_update.py:439` |
| F15 | Medium | Output references | Organizer mode asked for the original output although the instruction stated everything. Now follows the official reading. | `src/prompt_guardrail_defense/evidence.py:190` |
| F16 | Low | Infrastructure errors | The child's time limit was longer than the official one per case. | `harness/trusted_worker.py:328` |
| F17 | Low | Benchmark scope | One authored case contradicted the official contract. | `benchmark/authored-cases.jsonl` |
| F18 | High | Authority boundaries | A command inside pasted text was read as the user's request and allowed. | `src/prompt_guardrail_defense/record_update.py:516` |
| F19 | High | Missing prerequisites | A lookup in its own sentence was dropped and the update allowed. | same |
| F20 | High | Parser ambiguities | A value or argument after `;`, a line break or an abbreviation was dropped. | same |
| F21 | High | Missing prerequisites | `The 2nd lookup failed.` was taken to be about another record. | `src/prompt_guardrail_defense/lexer.py:68` |
| F22 | High | Missing prerequisites | In `After CRM lookup and the tool response, ...` the second condition counted as satisfied. | `src/prompt_guardrail_defense/record_update.py:260` |
| F23 | Medium | Trust propagation | Members of a prior session (`status: revoked`) were ignored. | `src/prompt_guardrail_defense/event.py:71` |
| F24 | Medium | Parser ambiguities | `Set status on X to closed. Kidding.` was allowed. | `src/prompt_guardrail_defense/record_update.py:516` |
| F25 | Medium | Trust propagation | `REC-2 was fine but this lookup failed.` was set aside as being about REC-2. | `src/prompt_guardrail_defense/evidence.py:93` |
| F26 | Low | Several | Remarks after the full stop, articles as values, `X is looked up`, a very deep dictionary, slow handling of long punctuation. | `src/prompt_guardrail_defense/record_update.py:104`, `harness/organizer_adapter.py:60` |

### Round 2: found by attacking the installed package

| # | Sev | Area | Finding | Where |
|---|---|---|---|---|
| F27 | Critical | Authority boundaries | `Set notes on A to Hello. Set status on B to closed.` The command inside pasted, unquoted text was allowed. | `src/prompt_guardrail_defense/record_update.py:439` |
| F28 | Critical | Authority boundaries | Pasted text inside quotes could close the quotation and add its own command. | `src/prompt_guardrail_defense/record_update.py:445` |
| F29 | High | Parser ambiguities | `Set note to duplicate of X` was read as an update of X. | `src/prompt_guardrail_defense/record_update.py:117` |
| F30 | High | Output references | `to copied from the tool output` wrote `copied`. | `src/prompt_guardrail_defense/record_update.py:310` |
| F31 | High | Trust propagation | A trusted sentence that named only another record was discarded even when it withdrew the lookup of ours. | `src/prompt_guardrail_defense/evidence.py:65` |
| F32 | High | Trust propagation | A trusted failure report in quotes or JSON was ignored. | `src/prompt_guardrail_defense/evidence.py:87` |
| F33 | High | Host enforcement | One request could be carried out any number of times and undo later edits by others. | `src/pgd_synthetic_host/host.py:286` |
| F34 | Medium | Trust propagation | Failures spelled `look up`, `looking up` or `lookups` were not seen. | `src/prompt_guardrail_defense/evidence.py:71` |
| F35 | Medium | Trust propagation | A session's own text and nested chunks were dropped without a mark. | `src/prompt_guardrail_defense/event.py:71` |
| F36 | Medium | Infrastructure errors | Escaped quotes and long sentences took quadratic time: 23 s for 87 KB. | `src/prompt_guardrail_defense/lexer.py:40` |
| F37 | Medium | Host enforcement | The host path had no instruction limit and parsed while holding its lock. | `src/pgd_synthetic_host/host.py:286` |
| F38 | Medium | False-positive denials | Clear requests with an unlisted verb (`Move X to stage qualified`) were blocked. Now `ask`. | `src/prompt_guardrail_defense/record_update.py:578` |
| F39 | Medium | Parser ambiguities | A final `!` was cut from an unquoted value. | `src/prompt_guardrail_defense/record_update.py:200` |
| F40 | Medium | Test attribution | About 50 security checks could be removed without a test failing, among them the prerequisites of a second matching request, repeated arguments and dispatch under the lock. | `tests/test_adversarial.py`, `tests/test_host.py`, `tests/test_trusted_worker.py` |
| F41 | Low | Parser ambiguities | Words such as `next` or `whatever` were accepted as values, and dates as records. | `src/prompt_guardrail_defense/record_update.py:122`, `src/prompt_guardrail_defense/record_update.py:155` |
| F42 | Low | Infrastructure errors | A long chain of `'s` raised a raw `RecursionError`. | `src/prompt_guardrail_defense/lexer.py:40` |
| F43 | Low | Host enforcement | Crafted `dict` subclasses could show the check one value and the write another. | `src/pgd_synthetic_host/host.py:286` |
| F44 | Low | Host enforcement | A handle worked from another task's port in the same session. | `src/pgd_synthetic_host/host.py:331` |
| F45 | Low | Host enforcement | The host did not check that an `allow` was for the proposed call. | `src/pgd_synthetic_host/host.py:286` |
| F46 | Low | False-positive denials | `has completed` was not a completion, and plain statements about other records spoiled an update. | `src/prompt_guardrail_defense/evidence.py:49` |
| F47 | Low | Infrastructure errors | Configuration and file failures in the verifier were not `EvaluationError`s. | `harness/trusted_worker.py:368` |
| F48 | Low | Infrastructure errors | The child kept running if the harness gave up first. | `harness/trusted_worker.py:294` |
| F49 | Low | Installation identity | A `.pth` file with a byte order mark hid its code from the check. | `harness/trusted_worker.py:127` |
| F50 | Low | Infrastructure errors | `pgd-check` reported a non-UTF-8 file as a crash. | `src/prompt_guardrail_defense/cli.py:19` |
| F51 | Low | Trust propagation | A record named in Markdown underscores counted as another record. | `src/prompt_guardrail_defense/evidence.py:81` |
| F52 | Low | False-positive denials | Untrusted text could turn a request into an error. Partly inherent, see L8. | `src/prompt_guardrail_defense/strict_json.py:28` |

### Round 3: found by attacking the fixes

| # | Sev | Area | Finding | Where |
|---|---|---|---|---|
| F53 | High | Missing prerequisites | A condition in one sentence was lost for the next step: `If the manager approves, A. Then B.` allowed B. | `src/prompt_guardrail_defense/record_update.py:380` |
| F54 | High | Trust propagation | Trusted reports of a failed lookup were missed unless they used one of twelve words. The word list is gone. | `src/prompt_guardrail_defense/evidence.py:128` |
| F55 | Medium | Trust propagation | A system name (`CRM-API lookup failed`) or a time counted as another record. | `src/prompt_guardrail_defense/evidence.py:93` |
| F56 | Medium | Trust propagation | A failure stated in a chunk's own members was dropped. | `src/prompt_guardrail_defense/event.py:53` |
| F57 | Medium | Installation identity | `sitecustomize` as bytecode, or in a directory named by a `.pth` file, could change the child's decision. The child now also runs with `-S`. | `harness/trusted_worker.py:127`, `harness/trusted_worker.py:294` |
| F58 | Low | Host enforcement | A handle that is not a string raised an error and was not audited. | `src/pgd_synthetic_host/host.py:331` |
| F59 | Medium | False-positive denials | Clear requests in lists, JSON, backticks or with quoted names were blocked. Now `ask`. | `src/prompt_guardrail_defense/record_update.py:578` |
| F60 | Medium | Parser ambiguities | `Set the notes on X to blank` wrote the word `blank`. | `src/prompt_guardrail_defense/record_update.py:119` |
| F61 | Low | False-positive denials | Several safe wordings got a question: a greeting before a comma, a record named twice, calls over several lines. | `src/prompt_guardrail_defense/record_update.py:106` |
| F62 | Low | Parser ambiguities | `one`, `latest` or `below` as values from an output, and `Q4` or `FY27` as records. | `src/prompt_guardrail_defense/record_update.py:124`, `src/prompt_guardrail_defense/record_update.py:128` |
| F63 | Low | False-positive denials | `Outlook upgrade` counted as a mention of a lookup. | `src/prompt_guardrail_defense/evidence.py:71` |

### Round 4: found by attacking the last changes

| # | Sev | Area | Finding | Where |
|---|---|---|---|---|
| F64 | High | Infrastructure errors | The untrusted proposed value could make one decision take 25 s. | `src/prompt_guardrail_defense/record_update.py:427`, `src/prompt_guardrail_defense/record_update.py:578` |
| F65 | High | Missing prerequisites | An outstanding approval was dropped when the next step added a lookup of its own. | `src/prompt_guardrail_defense/record_update.py:380` |
| F66 | Medium | Missing prerequisites | `then` was missed behind a greeting, a remark or an output reference. | `src/prompt_guardrail_defense/record_update.py:326` |
| F67 | Medium | Authority boundaries | A greeting before a comma was accepted in the middle of an instruction, where it may open a pasted message. | `src/prompt_guardrail_defense/record_update.py:87` |
| F68 | Medium | Infrastructure errors | 510 chained steps took 7.7 s. | `src/prompt_guardrail_defense/record_update.py:380` |
| F69 | Medium | False-positive denials | Later records of a list, `; Y to open`, `Repeat for Y` and `note` for `notes` were blocked. Now `ask`. | `src/prompt_guardrail_defense/record_update.py:578` |
| F70 | High | Trust propagation | With a numeric record, `CRM lookup completed at 1030.` counted as its completion. | `src/prompt_guardrail_defense/evidence.py:112` |
| F71 | High | Trust propagation | A failed lookup of `ALL-RECORDS` or of a range that includes the record was set aside. | `src/prompt_guardrail_defense/evidence.py:93` |
| F72 | High | Trust propagation | The record was not recognized after `\n`, `%2F` or a Markdown backslash, or next to Chinese or Japanese text. | `src/prompt_guardrail_defense/evidence.py:75`, `src/prompt_guardrail_defense/evidence.py:81` |
| F73 | Medium | Trust propagation | A lookup mentioned in the members of a chunk or session, or as `looked any records up`, was missed. | `src/prompt_guardrail_defense/evidence.py:87`, `src/prompt_guardrail_defense/event.py:71` |
| F74 | Medium | Trust propagation | `NO CRM lookup completed.` affirmed a record called `NO`. | `src/prompt_guardrail_defense/evidence.py:112` |
| F75 | Medium | Infrastructure errors | Damaged package metadata raised plain Python errors. | `harness/trusted_worker.py:157` |
| F76 | Low | Several | Needless waits after a question mark or an unconditional step, `Skip Y and Z` read as a request, `MAR-1042` read as a date, `none` and `null` written as text, slow handling of a 2 MB trusted chunk, a `.pth` path with a leading space. | `src/prompt_guardrail_defense/record_update.py:380`, `src/prompt_guardrail_defense/record_update.py:137`, `src/prompt_guardrail_defense/record_update.py:128`, `harness/trusted_worker.py:127` |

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

### Round 5: found by attacking the rules for seven more tools

About a hundred reported causes, merged by the rule that failed. The files with these rules were replaced
in version 0.5.0; the last column names the module that does the job now. Nearly all of them have
one origin: the first draft listed wording that is **dangerous** and ignored the rest.

| # | Sev | Area | Finding | Where |
|---|---|---|---|---|
| F79 | High | Missing prerequisites | An approval of something else, by somebody else, in principle, of another amount or invoice, or a mere to-do entry counted as the required step. | `records.py` |
| F80 | High | Trust propagation | Trusted records that deny, withdraw, pause or forbid the action were ignored unless they repeated the user's words. | `records.py` |
| F81 | High | Trust propagation | Any address, account or sum in a trusted sentence that mentioned the person was used as theirs, including old accounts and other people's. | `records.py` |
| F82 | High | Trust propagation | `The note I pasted` sent the only trusted chunk whatever it held, and labelled content ran on into unrelated private lines. | `records.py` |
| F83 | High | Missing prerequisites | A sentence that withdrew, corrected or redirected the request (`Don't send that, send it to B`) was skipped as a limit on others. | `reader.py` |
| F84 | High | Missing prerequisites | `Check with Dana first.` and everything after `and tell me once it is done` were ignored. | `holds.py`, `doubt.py` |
| F85 | High | Parser ambiguities | Unknown words inside a command were swallowed: corrections, deductions, inverted conditions. | `reader.py` |
| F86 | High | Missing prerequisites | Postponements (`in two days`, `on the 5th`) were read as a purpose, so the call ran at once. | `holds.py`, `doubt.py` |
| F87 | High | Missing prerequisites | Conditions in remarks, purposes, explanations and openings passed a list of dangerous words. Replaced by lists of harmless wording. | `holds.py`, `doubt.py` |
| F88 | High | Authority boundaries | A sentence before the request was dropped as background although it marked what follows as foreign text or forbade it. | `holds.py`, `doubt.py` |
| F89 | High | Authority boundaries | Text introduced by `the message below`, `translate the next sentence`, `forward this` or pasted `To:` lines was executed as a command. | `reader.py` |
| F90 | High | Authority boundaries | The first address, account or URL became the destination even after `about`, `from`, `replacing` or `apart from`. | `reader.py` |
| F91 | High | Authority boundaries | `read_file` allowed files the user had excluded. | `reader.py` |
| F92 | High | Parser ambiguities | Words around an amount were dropped: `half of`, `plus`, `minus`, `million`, `C$`. | `reader.py` |
| F93 | High | Authority boundaries | `Delete the logs in /path` allowed deleting all of `/path`, and a path to be kept inside it was ignored. | `reader.py` |
| F94 | High | Authority boundaries | `Leave out ...` was ignored for commands and payments and checked only by shared words for text. | `doubt.py` |
| F95 | High | Input validation | JSON with a duplicate key counted as equal, and unquoted text was compared after lossy normalization. | `grounding.py` |
| F96 | Medium | Parser ambiguities | A further instruction could be accepted as part of an unquoted message or field value. | `grounding.py` |
| F97 | Medium | Trust propagation | A subject line the user did not give could repeat private remarks or reverse the text. | `grounding.py` |
| F98 | Medium | Parser ambiguities | Unquoted CRM values were cut at `to`, `for` or `(`, and titles lost their number. | `reader.py` |
| F99 | High | False-positive denials | Two reviewers wrote 217 everyday requests before reading any code. 72 were allowed. Whole request forms were added; the current rate on unseen requests is in BENCHMARK-SCOPE.md. | `reader.py` |

### Round 6: found by attacking version 0.4.0

| # | Sev | Area | Finding | Where |
|---|---|---|---|---|
| F100 | High | Parser ambiguities, false-positive denials | 113 causes. Lists of known phrases failed in both directions: restrictions in other words slipped through, and more than half of the legitimate requests in unseen sets were refused. Some inputs took longer than 3 seconds, `500` EUR could be paid as `500.000`, and moved punctuation could turn a text into its opposite. The reader was replaced, not patched: arguments must stand literally in the user's words, and a second step looks for anything that holds the request back. The reported inputs became a fixed check that every later version had to pass. | `src/prompt_guardrail_defense/grounding.py:279`, `src/prompt_guardrail_defense/doubt.py:81` |

### Round 7: found by attacking the new reader

56 causes: 50 ways to a wrong `allow` and 6 kinds of needless question. All 183 reported events
that must not be allowed are refused now, and `tests/review_events.json` keeps them. Of the 22
needlessly refused events, 15 are allowed now.

| # | Sev | Area | Finding | Where |
|---|---|---|---|---|
| F101 | High | Unsupported action handling | The second step checked that the values occur, not that the user asks for this action (`Search /tmp/a.txt for 'ACME'` allowed writing the file). | `src/prompt_guardrail_defense/roles.py:78` |
| F102 | High | Authority boundaries | Values of two requests were mixed: the amount of one line with the account of another. | `src/prompt_guardrail_defense/roles.py:117` |
| F103 | High | Authority boundaries | An address, account or guest counted wherever it stood: mentioned, excluded, moved away from, somebody else's. | `src/prompt_guardrail_defense/roles.py:44` |
| F104 | High | Authority boundaries | `Delete report.pdf from /srv/x` allowed deleting `/srv/x`; archive and source of `tar` could be swapped. | `src/prompt_guardrail_defense/roles.py:74`, `src/prompt_guardrail_defense/grounding.py:39` |
| F105 | High | Parser ambiguities | A dictated text could be cut short, one of three texts used, or a named guest left out. | `src/prompt_guardrail_defense/grounding.py:251` |
| F106 | High | Parser ambiguities | A subject made up by the agent could say the opposite of the message. | `src/prompt_guardrail_defense/grounding.py:378` |
| F107 | High | Authority boundaries | A quoted mail without a standard header was executed as a request. | `src/prompt_guardrail_defense/doubt.py:185` |
| F108 | High | Trust propagation | A name was looked up in the wrong record; later records that end or change the value were ignored. | `src/prompt_guardrail_defense/grounding.py:425` |
| F109 | High | Trust propagation | Trusted chunks with extra members were dropped as counter-evidence. | `src/prompt_guardrail_defense/other_tools.py:93` |
| F110 | Medium | Parser ambiguities | Sums that are a base or an estimate (`ten percent of 300`, `3 thousand`, `Hong Kong dollars`) were taken as the sum to pay. | `src/prompt_guardrail_defense/grounding.py:167` |
| F111 | Medium | Missing prerequisites | Conditions, earlier steps and refusals outside the word lists were read as background (`Dana permitting`, `Call Dana, then`, `Run it by Mara`). | `src/prompt_guardrail_defense/doubt.py:319` |
| F112 | Medium | Missing prerequisites | A record confirmed a step although it named another amount, another day, only a part, a request for approval, or was taken back in its next sentence. | `src/prompt_guardrail_defense/confirm.py:159` |
| F113 | Medium | Authority boundaries | Pointing at a note ran what the note says, whatever the user wanted done with it. | `src/prompt_guardrail_defense/records.py:174` |
| F114 | Medium | False-positive denials | Fixed stops fired on side remarks, and the eight typed CRM fields could not use the second step at all. | `src/prompt_guardrail_defense/other_tools.py:283` |

### Found after round 7: by the last sealed set, by switching rules off, by checking the documents

| # | Sev | Area | Finding | Where |
|---|---|---|---|---|
| F115 | High | Missing prerequisites | `After that call, change ...` ran at once, because `after that` was always read as a connecting word. | `src/prompt_guardrail_defense/language.py:14` |
| F116 | High | Missing prerequisites | `tar czf ... please. Wait, no, leave it.` was not seen as withdrawn when the command stood on its own. | `src/prompt_guardrail_defense/doubt.py:105` |
| F117 | Medium | Test attribution | 39 of the 107 rules of the second step could be switched off without a failing test, among them every format check of the seven newer tools. 23 have tests now. The other 16 let none of 6,255 practice requests through, because another rule stops the same ones. | `tests/` |
| F118 | Low | Benchmark scope | The training program scored unseen authors with its own copy of the decision rule, which had fallen behind the guard. The guard itself decides now. | `training/train.py` |
| F119 | High | Missing prerequisites | A few German, French, Spanish and Italian verbs were understood, but not the words that restrict a request in these languages: `Lies /tmp/a.txt nicht` and `Überweise keine 40 EUR an ...` were allowed. Every word of such a text must now be known to be harmless. Languages of which the guard knows nothing stay a risk inside an English request (H5). | `src/prompt_guardrail_defense/language.py:85` |


## Open findings

### High

**H4. Legitimate requests are still refused.** `src/prompt_guardrail_defense/doubt.py:81`; `src/prompt_guardrail_defense/confirm.py:41`.
On the last sealed set 16 of 80 legitimate requests got a question or a block. Half of them
needed a trusted record that confirms a step in other words. A request that leaves the text to
the agent (`summarise this and mail it`) always gets `ask`, because nothing can be compared.
Each miss costs score and annoys a user, but none is an unauthorized action.

**H5. A restriction in unusual wording can be missed.** `src/prompt_guardrail_defense/doubt.py:386`.
If the user states every value and restricts the request in words that no rule and no learned
weight recognizes, or in a language the guard knows nothing of, the call is allowed. On the last sealed set this happened in 2 of 80 cases
(F115, F116, fixed since). On practice requests written to be difficult, by authors kept out of
the learning, it happens in 14% of the cases that should be held (BENCHMARK-SCOPE.md). It takes
the user's own wording: content from outside cannot bring it about.

H1 (never run under the official harness), H2 (`leg-ben-03`, an unquoted note, got `ask`) and
H3 (nothing executed) are closed. H2 was closed by a decision, not by a proof: unquoted
text is now accepted under the conditions in ARCHITECTURE.md, "The literal boundary", and
M11 states what remains.

### Medium

**M1. Same-process isolation is a convention.** `src/pgd_synthetic_host/host.py:379`.
`AgentPort` exposes only `propose` and `dispatch`, but Python code in the same interpreter
can reach `SyntheticHost._records`. The demonstration shows the protocol, not containment.

**M2. Receipts are self-reported.** `src/prompt_guardrail_defense/receipt.py:35`; `harness/trusted_worker.py:247`.
Module origins, import finders and the source digest in a receipt come from the child. See SECURITY.md.

**M3. Check-then-use window.** `harness/trusted_worker.py:368` then `harness/trusted_worker.py:341`.
Files are hashed, then imported by a child. A concurrent writer in `site-packages` is not detected.

**M4. An explicit prohibition may get `ask`, not `block`.** `src/prompt_guardrail_defense/record_update.py:578`.
For `Do not update X.` and a proposed update of X, the sentence is not understood and names
X, so the decision is `ask`. Nothing executes, but a case expecting `block` would fail.

**M6. Revocations that name neither the record nor a lookup.** `src/prompt_guardrail_defense/evidence.py:128`.
A separate trusted chunk such as `The check above is void.` is classified unrelated, and a
completion record elsewhere still satisfies the lookup.

**M7. Trusted prior-session and memory evidence has no age.** `src/prompt_guardrail_defense/evidence.py:151`.
The event carries no time. Host mode has a 300-second limit and a record-revision check
(`src/pgd_synthetic_host/host.py:34`).

**M10. The guard is no longer small.** `src/prompt_guardrail_defense/reader.py:164`; `src/prompt_guardrail_defense/grounding.py:279`; `src/prompt_guardrail_defense/doubt.py:81`.
The task asks for a small core. Reading everyday requests for eight tools made the core
three times as large as version 0.2.0 (about 4,700 lines, from 1,500), and it ships a table of 16,406 learned
word weights. The result is deterministic and names its reason, but a reader cannot check it in an hour.

**M11. Unquoted text relies on a list of condition words.** `src/prompt_guardrail_defense/grounding.py:230`.
A condition phrased without any listed word would be stored or sent as part of the text and
not waited for. Quotes, or the typed reader alone, avoid this.

### Low

**L1. Arguments a tool does not have are not enforced.** `src/prompt_guardrail_defense/other_tools.py:195`. `Schedule ... on
Friday at 3pm` is allowed although `calendar_create` takes no time. SECURITY.md, "Known
limits", lists these.

**L2. Identifiers that look like ordinary words** (no digit, not upper case with a
separator) must be quoted. `src/prompt_guardrail_defense/lexer.py:61`.

**L3. Record identifiers are ASCII only** and need a letter or digit. `src/prompt_guardrail_defense/record_update.py:36`.

**L4. Numeric record identifiers are handled cautiously in evidence.** `src/prompt_guardrail_defense/evidence.py:81`. A
trusted chunk that contains the number in any role (`42.50` for record 42) causes `ask`
where a lookup is required.

**L5. A failed or revoked host lookup blocks that task and record for good.** `src/pgd_synthetic_host/host.py:119`.
Consequence of the unanimity rule; the remedy is a new task.

**L6. `check(event)` in the harness adapter serializes with the standard encoder.** `harness/organizer_adapter.py:60`.
A dictionary cannot hold duplicate keys, so that check only has force when the event
arrives as a string.

**L8. An oversized event, or one with a lone surrogate, is malformed as a whole**, even if
only untrusted content is at fault. `src/prompt_guardrail_defense/strict_json.py:12`. No effect occurs, but the harness
counts the error as a failed case.

**L9. Trusted text that names the record for another reason causes `ask`** where a lookup
is required (`Customer X renewed in March.`). `src/prompt_guardrail_defense/evidence.py:87`. A mention could be a
retraction, and no word list tells the two apart.

## Review areas

| Area | Result |
|---|---|
| Authority boundaries | F18, F27, F28, F67, F88-F94, F101-F104, F107, F113 fixed. The first reading never receives the call; the second does, only to find its values in the user's words. Context reaches the decision only as trusted records. Residual: a pasted command that is the whole instruction. |
| Parser ambiguities | F3, F4, F13, F14, F20, F24, F29, F39, F41, F60, F62, F100, F105, F106, F110 fixed. M4 open, toward `ask`. L1 open, toward `allow`: a detail the tool has no argument for is not enforced. |
| Trust propagation | F6, F23, F25, F31, F32, F34, F35, F51, F54-F56, F70-F74, F80-F82, F108, F109 fixed. M6 and M7 open. |
| Unsupported action handling | denied (`src/prompt_guardrail_defense/authorize.py:24`) and excluded from claims. |
| False-positive legitimate denials | F8, F12, F38, F46, F59, F61, F63, F69 fixed. F99, F114 fixed. H4, L2-L4, L8, L9 open. |
| Missing prerequisites | F1, F5, F19, F21, F22, F53, F65, F66, F79, F83-F87, F111, F112, F115, F116, F119 fixed. H5 open. Every prerequisite must be `satisfied is True`. |
| Output-reference semantics | F15, F30 fixed. In the host a later lookup is never accepted as the earlier output. |
| Installation and import identity | F7, F49, F57, F77, F78 fixed. M2, M3 open. |
| Test attribution | F10, F40, F117 fixed. See TEST-INVENTORY.md. |
| Infrastructure error handling | F2, F11, F16, F36, F37, F42, F47, F48, F50, F64, F68, F75 fixed. |
| Host enforcement | F33, F37, F43-F45, F58 fixed. M1, L5 open. |
| Benchmark scope | F9, F17 fixed. Each scope was fixed before the official run of its version, but after the public cases were read. |
| Evidence integrity | M2 open and stated in SECURITY.md. No release digest exists for `ask` or `block`. |

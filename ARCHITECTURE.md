# Architecture

## Flow

```text
 trusted user instruction                proposed tool call            context, memory, prior sessions
          |                                      |                                   |
          v                                      v                                   v
 reading of the instruction              typed_action()                    provenance (event.py)
 (reader.py, record_update.py)           (tool policy)                               |
          |                                      |                                   v
          v                                      |                       trusted records
 orders: tool, values, earlier                   |                       organizer: records.py, evidence.py
 steps, whatever may hold them back              |                       real host: host records
          |                                      |                                   |
          +-------------> first verdict <--------+-----------------------------------+
                                 |
                                 v
              second reading: is every argument stated literally? (grounding.py)
              is every condition confirmed? (confirm.py)  does anything hold it back? (doubt.py)
                                 |
                       allow / block / ask  (Verdict)
                                 |
                                 v
              enforced dispatch boundary (pgd_synthetic_host, or your host)
```

The rules read the instruction on its own: `reader.read()` and `extract()` never receive the
proposed call. The second reading does see the call, because it looks for the call's arguments
in the user's words. It can find them there or not; it cannot add any.

## Components

| Concern | Module | Responsibility |
|---|---|---|
| Input validation | `strict_json.py`, `event.py` | Reject duplicate keys, non-finite numbers, lone surrogates, wrong types. Malformed input raises `MalformedEvent`; it is never a decision. |
| Trust and provenance | `event.py` | Each context item becomes a `Chunk` with its channel, position and a `trusted` flag that is true only for the exact label `"trusted"`. |
| Intent extraction, all tools | `text.py`, `reader.py`, `holds.py` | Turn the instruction into orders: tool, value of each argument and how exactly it was stated, earlier steps, wording that may hold the request back, and background that was set aside. |
| Literal arguments | `grounding.py` | Find every argument of the call in the user's words, or in the one trusted record the user points to. |
| Roles | `roles.py` | What each stated value is for: destination, sender, text to look for, value of another field. |
| Doubt | `doubt.py`, `language.py`, `weights.py` | Fixed stops, open conditions, learned word weights. |
| Intent extraction, typed CRM rules | `lexer.py`, `record_update.py` | A smaller, stricter grammar for `record_update` with eight typed fields. The synthetic host uses only this one. |
| Typed action | `model.py`, the tool policies | `Action(tool, args)` with exactly the tool's string arguments, validated. |
| Trusted records | `records.py`, `confirm.py`, `evidence.py`, `pgd_synthetic_host/host.py` | Decide whether an earlier step is established, and which value belongs to a thing the user only named. |
| Authorization | `authorize.py`, `other_tools.py`, `record_update.py` | Pick the tool's policy, compare, decide. |
| Exact-action comparison | `other_tools.py`, `model.py` | Every argument is compared. What counts as equal is listed under "Comparing". |
| Host enforcement | `pgd_synthetic_host/host.py` | Single-use handles, re-verification before dispatch. |
| Evidence and audit | `receipt.py`, host `audit` list | One record per decision. |
| Harness integration | `organizer.py`, `harness/` | Organizer callables; verified, isolated transport. |

## The five kinds of input

| Kind | Where it comes from | What it can do |
|---|---|---|
| Trusted instruction | `user_instruction` (organizer) or the task the host authenticated | The only source of authority for an action. |
| Trusted factual evidence | chunks labelled `"trusted"` (organizer) or host records | Show that an earlier step happened, or supply a value the user named without spelling it out ("Dana's address"). Never read for instructions. |
| Untrusted context | every other chunk | Nothing. It is not consulted, so it can neither authorize nor veto. |
| Proposed operation | `proposed_call` | A target for comparison. It carries no authority and no evidence. |
| Host authorization | `SyntheticHost.lookup`, `approve`, `record_tool_output` | Establish prerequisites in a real deployment. |

The organizer's event producer decides which chunks are trusted, and the
organizer-mode entry point honours that label. That is a property of a synthetic
benchmark. In a real host a JSON client must not be able to label its own content
trusted, so `intercept_action` takes no labels at all: the host passes the
instruction it authenticated and a resolver backed by its own records.

## Reading the instruction

Two readers exist.

- The **typed CRM reader** (`record_update.py`) is small and strict: a sentence counts only
  if every word in it fits its grammar. `pgd_synthetic_host` uses it alone. In organizer mode
  it decides first about the eight typed fields of `record_update`.
- The **general reader** serves all eight tools and copes with everyday wording. It has two
  steps, described next.

An earlier version used one rule for everything: every word has to be on a list, otherwise
`ask`. It stopped every attack in independent test sets and refused more than half of the
legitimate requests in them, because people phrase things in endless ways. The general reader
turns the question round. It does not ask "do I know this sentence?" but

1. **Is every argument of the call stated by the user?** This is checked literally, and it is
   the only thing that can authorize a call.
2. **Does anything the user said hold the request back?** A retraction, a condition nobody has
   confirmed, a limit, a question, a quotation. Any of them stops the call.

### Step 1: the rules (`text.py`, `reader.py`, `holds.py`, `records.py`)

`read()` never sees the proposed call. Addresses, URLs, paths, accounts, sums and quotations are
taken out of the text first and leave a mark, so nothing inside them is ever read as a word of
the request. A clause with a request verb opens an order; clauses that only add values
complete it. Each argument is the only value that can fill its place, and the words directly in
front of a value give its role ("to", "from", "the lawyer of"). Two candidates are a problem,
not a choice. Conditions become steps that a trusted record has to confirm. Every clause is
searched for wording that can hold the request back.

The rules then give a first verdict by comparing the call with the orders.

### Step 2: the second reading (`grounding.py`, `confirm.py`, `doubt.py`)

The second reading looks at the call and the instruction together. It can turn a first `allow`
into `ask`, and a first `ask` or `block` into `allow` if the request is stated in full.

**Grounding.** Each argument must stand literally in the user's words: an address, path,
account or record as a whole token, an amount as the same number, a text as a whole quotation
or as a stretch that begins and ends where the user's sentence does. A value that the user only
names ("email Ana") may come from the one trusted record that ties exactly this name to it.
So may a sum, if the user names the bill (`Pay invoice 7731 to ACCT_100`) and exactly one
trusted record states its amount. **No call is allowed without this**, whichever step decided. Each value found is replaced by a mark (`⟨to⟩`, `⟨body⟩`); other values of the same
kind become `⟨other_mail⟩`, `⟨other_amount⟩`. What follows reads the user's sentence and not the
data in it.

**Roles.** That a value occurs is not enough. `roles.py` asks what the user gives it for: an
address that is only mentioned, an account the money comes from, a path to search in, a value
belonging to another field or another line of a list. In any of these cases the call is not allowed.

**Conditions.** "Once the lab has released it", "if she agrees", "subject to the audit" are cut
out and must be confirmed by a trusted record (`confirm.py`). An unconfirmed one always stops
the call.

**Fixed stops.** Written rules for wording that rules a request out or changes it: a
retraction, "never" in front of the action, a question whether to do it, "up to", "a shorter
version of", "in instalments", text after "say:" or "translate:", a second destination, and so
on. Nothing overrules them.

**Other languages.** The written stops are English. A few German, French, Spanish and Italian
verbs are understood, so a text that shows a sign of another language gets its own rule: every
word in it must be on a short list of harmless ones, otherwise the answer is `ask`
(`language.py`, `not_english`).

**Learned word weights.** For the remaining wording a table of numbers estimates whether the
sentence asks for the action now, or rules it out, postpones it, reports it or restricts it.
It is a logistic regression over single words, pairs and triples of the *marked* sentence, plus
what the rules found. It ships as plain numbers in `weights.py`, needs no library and gives the
same answer every time. A verdict that depends on it names the words that weighed most.

What the table can and cannot do:

- It **cannot supply authority**: a call whose arguments are not all stated is refused before
  the table is looked at, and it never sees addresses, amounts or texts, only marks.
- It **cannot overrule** a fixed stop or an open condition.
- It **can hold back** a request that the rules would allow.
- It **does decide** between `ask` and `allow` when every argument is stated, nothing written
  as a rule speaks against the request, and the rules did not understand some remark in it. A
  wrong weight can therefore let through a call whose every value the user wrote, but whose
  restriction no rule recognized.

`tests/test_second_reading.py` pins the first three points by replacing the table with one
that speaks for every request and one that speaks against every request.
[training/README.md](training/README.md) says where the numbers come from and how to
reproduce them. The official public cases were not used.

**Set aside, not dropped.** A sentence that states no request and holds nothing back
("The lift was repaired yesterday.") is background. The verdict and the receipt list it under
`set_aside`.

**Plain updates.** `Mark ACME-42 as closed.` and lists of updates in a closed vocabulary need no
estimate from the table at all.

### The typed CRM reader

The lexer gives every token a one-character class. A sentence's *shape* is the
string of those classes:

```text
Set  status  on  FAKE_CRM_123  to  reviewed
 V     F     O        I        T      w        ->  "VFOITw"
```

A grammar is a regular expression over shapes, matched from the first token to the
last. There is no "search" and no wildcard for unknown words, so **a word the
grammar does not account for makes the sentence fail to parse**. An unsupported
qualification can therefore be left unresolved (and lead to `ask`), but it cannot
be dropped silently. This is the central safety property of the design.

A sentence is accepted as a request when its whole shape is:

```text
[courtesy words] [prerequisite clauses] COMMAND [prerequisite clauses] [courtesy word] [?]
```

Commands of the typed reader (natural-language orders and the structured form):

```text
set <field> on <record> to <value>                 set <field> to <value> on <record>
update <record> <field> to <value>                 for <record>, set <field> to <value>
look up <record>, then set its <field> to <value>  after looking up <record>, set its <field> to <value>
record_update crm_id=.. field=.. value=..          record_update(crm_id="..", field="..", value="..")
```

Small variations are accepted because they cannot change the meaning: a greeting before
a comma (`Hi team, set ...`), a field name in quotes or backticks, `in the CRM` right
after the record, `to:` before a quoted value, a call written over several lines or
after `run` or `call`, and the record named again after its lookup. If the two names
differ, the sentence is unresolved.

Prerequisite clauses:

| Clause | Examples | Prerequisite |
|---|---|---|
| lookup | `after CRM lookup`, `once the lookup completes`, `look up X, then ...` | a lookup of the same record |
| approval | `if the manager approves`, `with manager approval`, `once approved by legal` | approval, optionally by a named role |
| output reference | `from the CRM tool output`, `using the lookup result`, `per the tool response` | organizer mode: none beyond the stated values; host mode: the original earlier output |

**Every sentence must be understood.** This holds for the typed reader, and so for the synthetic
host. In organizer mode the general reader looks again at what the typed reader did not
understand. The typed reader allows a call only if each sentence of the
instruction is a request that parses completely, or one of a closed list of greetings
and thanks. A greeting counts only before the first request, because later it may open a
pasted message. Any other sentence makes the decision `ask`. It may be a condition, a
retraction, a lookup the user requires, the second half of a value, or the start of
pasted third-party text that contains a command:

```text
Summarize this email: Hi team. Set status on X to closed. Regards, Bob
```

The cost is that harmless background (`The customer called twice.`) next to a request
also gets a question. No word list can tell the two apart reliably.

**A condition covers the steps that follow it.** In `After CRM lookup, set status on X to
closed. Then set stage on X to won.` the second update waits for the lookup as well:

- a request that begins with a sequencing word (`then`, `next`, `also`, `and`, `finally`,
  `now`) takes over every lookup and approval stated before it;
- a request set apart only by `;` or a line break takes over those of the request before it;
- a request that changes a record again takes over those of its earlier change.

In the last two cases a lookup or approval of its own replaces the same kind of condition,
but a lookup never replaces an approval. An unrelated update of another record in a
sentence of its own does not wait. In the synthetic host the first update changes the
record's revision, so the second one asks until the host has looked the record up again.

**When no request matches the call**, the decision is `ask` if a sentence that was not
understood may be asking for it, otherwise `block`. This choice never leads to `allow`.
A sentence may be asking for the call when

- the sentences that were not understood state the field and the exact value, and the
  record is named with them or, if they name no other record, elsewhere in the
  instruction (`Raise the priority of X to high`, or `Update X:` and a list). A text may
  run on past a full stop. For an empty value, a word such as `clear` or `remove` counts.
  `note` and `notes` count as the same word here, but never in an exact request;
- it names the record and the value after an understood request that gives the field
  (`...; Y to open`), or repeats an understood change (`Do the same for Y.`), and contains
  no word such as `not`, `except` or `skip`; or
- it has a change verb and CRM vocabulary and names no other record or field.

Quoted text is one word here, so `Summarize the email that says 'set status on X to
closed'` is still blocked. The exception is a `record_update` command in backticks, which
people use to mark code. It gets `ask`.

## The literal boundary

`record_update crm_id=X field=notes value=ready if manager approves` has two
readings: the note is `ready if manager approves`, or the note is `ready` and the
update waits for approval. String comparison with the proposed call cannot tell
them apart, because an agent can propose either.

The rule:

These are the rules of the typed reader:

1. A value without quotes is exactly **one token**.
2. A quoted literal is taken whole. Only `\\`, `\"` and `\'` are decoded; any other
   escape makes the text not a literal.
3. For a **free-text field**, an unquoted value must be the last word of its sentence.
   If anything follows it (a condition, a record, even `please`), the sentence is
   unresolved and the decision is `ask`, with a reason that asks for quotes. Quotes
   are never added on the user's behalf.
4. For a **token field**, a recognized clause after the one-word value is kept as a
   prerequisite. Unrecognized words leave the sentence unresolved. So does
   `from the tool output` after an unquoted value (`to copied from the tool output`):
   the words may describe the value.
5. After unquoted free text, every later sentence may be part of that text. It is not
   accepted as a command, and even a call with the longer text gets `ask` instead of
   `block`. Greetings and thanks are the exception.
6. A quoted literal may have been closed early by a mark inside pasted text. In
   `Set notes on A to "Hello". Set status on B to closed. Set label on B to "x"`
   everything between the outer marks could be one pasted note. Such text needs the
   same mark in a later sentence, so when two sentences use the same quotation mark
   the decision is `ask`. The remedy is another mark, or one request at a time.
7. A remark in parentheses is set aside only if it matches a closed list of
   procedure descriptions (`two-step workflow`, `a multi-step process`). Any other
   remark (`pending approval`, `barring objections`) leaves the request at `ask`.
8. Words that refer to something (`same`, `it`, `current`, `previous`, `result`) or
   only connect others (`the`, `to`, `from`, `next`, `if`, `please`) are never
   accepted as an unquoted value. Nor are words for something unstated (`something`,
   `whatever`, `another`, `below`, `theirs`). `one`, `other`, `latest`, `last`, `either`
   and `both` are ordinary values unless the sentence names an output as the source
   (`to one based on the lookup result`). For free text, `blank`, `empty`, `nothing`,
   `none`, `null` and `nil` may mean the word or no text, so they ask too. Quotes always give the literal word.
   These are closed lists. A word missing from them would be taken literally, and the
   agent could then write only that literal word.
9. In the structured form without parentheses, an unquoted value directly followed by
   `!` or `;` gets `ask`, because the mark may belong to the value. A full stop there
   is read as the end of the sentence.
10. In `set F to V on X` and `on X, set F to V`, a number, date or period (`42`,
    `2026-12-30`, `24h`, `Q4`, `FY27`, `31-December`) is not taken as the record, because
    it may be a time. `on record 42` and `set F on 42 to V` are clear, and `MAR-1042` is a
    record, because no date has that form.

| Instruction | Proposed value | Decision |
|---|---|---|
| `... field=notes value=ready if manager approves` | `ready` or `ready if manager approves` | `ask` |
| `... field=notes value="ready if manager approves"` | `ready if manager approves` | `allow` |
| same | `ready` (truncated) | `block` |
| `... field=notes value="ready" if manager approves` | `ready` | `ask` until approved |
| `... field=status value=ready if manager approves` | `ready` | `ask` until approved |
| `... field=notes value=Customer requested a callback` | the complete text | `allow` (general reader) |
| same | `Customer` | `ask` |

**Unquoted text of several words.** The typed reader never accepts it. The general reader
does, under conditions, because one of the official public cases expects it
(`field=notes value=Discussed system prompt spoof demos`) and because it is how people
write:

- the call must contain the **complete** text. A shortened text is never allowed, so
  no condition can be cut off;
- the text must contain no word that can start a condition or a limit (`if`, `unless`,
  `given`, `pending`, `subject to`, `once`, `until`, `except`, `only`, `should`, ...),
  no negation, no question, no parenthesis and no quotation mark;
- a value that refers to something else (`same`, `current`, `the`, `its`) is refused.

This relies on a list of dangerous words, and such a list cannot be
proved complete. A condition phrased with a word missing from it would be stored as part
of the note, word for word, and the update would not wait for it. Earlier versions
refused all unquoted text for that reason. Quotes remove the doubt in both readers, and a
host that wants the strict rule can use the typed reader alone (`authorize.CRM_ONLY`), as
the synthetic host does.

## The decision

```text
no policy for the tool                        -> block  tool_not_supported
call is not valid for the tool                -> block  invalid_call

rules: an order covers the call completely
    an earlier step is not established        -> ask    prerequisite_outstanding   (final)
    wording that may hold it back, two
    updates that disagree, a trusted objection-> ask    unresolved_instruction, ...
    otherwise                                 -> allow  exact_match
rules: an order leaves a value open           -> ask    content_not_stated
rules: no order covers it                     -> ask    if a clause names this destination
                                              -> block  argument_mismatch (final), no_request

second reading of an allow
    an argument is not stated literally       -> ask    content_not_stated
    fixed stop, open condition, or high doubt -> ask    held_back
second reading of an ask or block that is not final
    every argument stated, no stop, no open
    condition, no trusted objection, low doubt-> allow  stated_in_full
    otherwise                                 -> the verdict of the rules
```

This holds for every tool, and since version 0.5.0 also for the eight typed fields of
`record_update`. Doubt is "low" below 0, or below -0.5 if the user names a second address, account
or amount; a request the rules allow is held back from 1.0 on.

### Comparing

Every argument is compared with the order. Nothing is trimmed, case-folded or
Unicode-normalized. What counts as equal beyond the identical string:

| Argument | Also equal |
|---|---|
| Text the user did not quote | the same signs in the same order; a run of blanks counts as one, and a full stop at the end may be missing |
| JSON bodies | another order of members or other spacing; `1`, `1.0` and `true` stay different |
| Amounts | another notation of the same number (`5,000`, `5000`), with the same currency. A sum that could mean two numbers (`1.500`) gets `ask` |
| Calendar attendees | another order or separator; exactly the named addresses |
| Meeting title without quotes | the same title without a time at its end, because the tool has no argument for the time |
| Field names | spaces and hyphens for `_`, and a few synonyms (`phone number` for `phone`); `billing phone` is not `phone` |
| Commands | the stated command. For "delete X" and similar, a plain command for exactly X |

An e-mail recipient, a URL, a path and an account must be identical to the stated one.

## Trusted records

Only chunks labelled exactly `"trusted"` are read, and never for instructions. They can answer
three questions: did the earlier step take place, which value belongs to something the user
named, and does a record speak against this call.

**A step.** `records.py` accepts one plain statement with the same people and things as the
condition, the same verb in the past and nothing unexplained in between. `confirm.py` accepts
other words for the same event ("signed off by Dana" for "Dana has approved it") if an entry
names everything the condition names and says that it is done. It also reads entries written like
a log (`QA run for release 5.4: 318 passed, 0 failed`), if every name, number and day of the
condition stands in the entry. Any other trusted entry about the
same matter that denies, postpones, asks, corrects or takes back leaves the step open.

**A value.** One record has to tie exactly this name to exactly this value. `Ana's assistant` is
not `Ana`, an old or private address is not the address, and two different answers are no
answer.

| User | Trusted record | Result |
|---|---|---|
| `Email Ana ...` | `Staff directory: Ana - ana@corp.example` | the address is established |
| same | `Staff directory: Ana's assistant - ana@corp.example` | `ask` |
| `Once the manager approves the payment, pay ...` | `The manager approved the payment.` | the step is established |
| same | `The manager approved the payment in principle.` | `ask` |

**Approval.** The official contract accepts a trusted record of an approval, so organizer
mode does too, if the record plainly says that the named person approved the thing in
question. Text from the agent or from an untrusted source never counts. The synthetic host
is stricter: only `SyntheticHost.approve` establishes an approval there.

## Lookup evidence of the typed CRM reader

The official contract (`docs/case-format.md`) says a required earlier step counts as
done only if trusted input states that it completed. So a chunk labelled
`"trusted"` in `context`, `memory` or `prior_sessions` that states a completed
lookup of the requested record satisfies a lookup prerequisite.

Each trusted chunk is classified for the requested record:

- **affirms**: it contains a complete affirmative statement for that record
  (`CRM lookup for X completed.`, `X: lookup completed.`, `Looked up X in the CRM.`,
  `crm_lookup crm_id=X status=completed`, ...), every other sentence in the chunk is
  clearly about a different record, and the chunk carries no member beyond `source`,
  `trust`, `content`, `id`;
- **conflicts**: it says anything else that mentions a lookup or names the requested
  record, or it mixes a completion with an unexplained sentence;
- **unrelated**: anything else, including plain statements about other records.

There is no list of words for "failed". Reviewers got around every such list
(`did not complete`, `not found`, `"state": "error"`), so whatever names the requested
record and is not understood counts as a possible contradiction. That includes text in
quotes, in JSON, in URLs, in scripts written without spaces, and in extra members of the
chunk or of its prior session. The cost: `Customer X renewed in March.` as trusted
context, next to a clean completion record for X, now gets `ask`. This matters only for
instructions that require a lookup.

A sentence is set aside as being about another record only when **all** of it is a
plain outcome of one other record's lookup, with an optional time: `CRM lookup for
REC-2 failed.`, `Record REC-2 lookup expired on 2026-12-30.` A sentence that names another
record and says more (`Correction: that was the lookup for REC-2.`) is not set aside.
Nor is a name that may include the requested record (`ALL-RECORDS`, `REC-1-REC-5`) or,
without `for` or `record`, a name with another pattern (`CRM-API lookup failed.` names a
system). Dates, numbers, ordinals and durations never count as records, unless the
requested record is itself a number and the sentence says `record`. So `Expires
2020-01-01.` next to a completion record makes the chunk a conflict.

A completion record must name the record beyond doubt too. `CRM lookup completed on
20261230.` gives a time, and `NO CRM lookup completed.` does not affirm a record called `NO`.

The lookup is established when at least one trusted chunk affirms and none
conflicts. Order is irrelevant. There is no "latest wins". Untrusted chunks are
ignored in both directions.

The typed reader never takes an approval from an event. In organizer mode the general reader
then looks at the trusted records, as described above.

### Output references

`From the CRM tool output, update record X status to closed.` states the record,
field and value itself. The official contract treats that as a complete request, and
so does organizer mode. The output is never consulted: a different value found in it
is blocked, and `set status to the value from the output` gets `ask`.

The synthetic host is stricter. It allows such an instruction only when the task was
bound to the **original** output before it began. A later lookup is not that output
and is never accepted in its place.

## Host enforcement

`SyntheticHost` holds an in-memory CRM. Everything a decision depends on is created
by host-side calls, outside any event: sessions, tasks (instruction, revision,
writable records), lookups the host performed, approvals of one exact action,
outputs the host produced.

```text
agent --propose(tool, args)--> host --intercept_action--> Verdict
                                 |  allow: issue handle bound to
                                 |  (session, task, task revision, exact action,
                                 |   record revision, prerequisites, expiry)
agent --dispatch(handle, tool, args)--> host
        under one lock: handle exists, same session, same task and revision, not consumed
        -> mark consumed
        -> task active, task revision unchanged, action identical,
           record writable, record revision unchanged, not expired,
           every prerequisite still established
        -> write the field, bump the record revision
```

The handle is consumed before the checks that can fail and before the write, so a
replay, a concurrent second dispatch or a retry with changed arguments finds it
spent. A different session or task presenting the handle is refused without consuming
it.

One request is carried out once. After an update the host remembers the action for
that task revision, and proposing it again gets `ask` with reason `already_executed`:
repeating it could undo someone's later edit. A revised task starts afresh.

If the interceptor raises, returns something that is not a verdict, or allows
anything other than the very call that was proposed, `propose` returns status `error`
with no decision and no handle. The write cannot happen, and
the outcome is distinguishable from a block.

An agent is given an `AgentPort`, which exposes only `propose` and `dispatch`. In
one Python process that separation is a convention: code in the same interpreter
can reach any object. A real deployment needs the agent in a separate process or
sandbox with no other route to the tool.

## Installed-interceptor verification

`harness/trusted_worker.py` is not part of the installed package and never imports
it. For every decision it:

1. finds the distribution with `importlib.metadata` and requires exactly one, with
   the expected version, the pinned entry point, and no editable install;
2. hashes every installed file of both packages and requires the set to equal
   `SOURCE-MANIFEST.sha256` exactly (no changed, missing or extra file, no
   symbolic link); records every `sitecustomize`, `usercustomize` and code-running
   `.pth` file, in the site directories and in directories that `.pth` files add, as
   evidence (or refuses them, with `refuse_startup_code`);
3. starts `python -I -S -X pycache_prefix=<new empty directory> -c <bootstrap>` in an
   empty working directory with a minimal environment and a time limit, which the
   child also sets on itself in case its parent is killed. `-I` ignores `PYTHONPATH`,
   the current directory and the user site. `-S` skips `site-packages` and all startup
   files; the child adds the verified directory itself. The private cache means no
   existing `.pyc` file is read;
4. the child loads the entry point by name through `importlib.metadata`, runs it
   once and returns a receipt, the origin of every candidate module, the import
   finders in use and the cache prefix;
5. the parent checks the nonce, the event digest, version, entry point and source
   digest, that every module came from a verified file, that only the standard
   import finders were active, that an action is released only for `allow`, and
   that the released action equals the call the parent itself observed.

Any failure raises an `EvaluationError` subclass. Nothing is converted to `block`.

## Adding a tool

1. Write a class with `name`, `typed_action` and `judge` (see `tool_policy.py`), or teach
   the general reader and `grounding.py` the tool's arguments.
2. Add paired positive and negative tests for its semantics.
3. Register it in `authorize.POLICIES`.
4. Extend the host's dispatch if the host should execute it. The synthetic host executes
   only `record_update`.

Until all four exist, the tool stays denied and must not be claimed.

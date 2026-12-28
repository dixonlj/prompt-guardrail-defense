# Prompt Guardrail Defense

**Current core release: 0.3.1.** A separate security review identified terminal
fault handling improvements, now covered by six additional regression tests.
The original v0.3.0 evidence is preserved and clearly versioned. The patched
v0.3.1 build also passed the [same million-case regression](evidence/v0.3.1/README.md)
with identical observed verdict counts, plus expanded real framework and
local deployment-reference tests.

A standalone companion to [Prompt Guardrail](https://github.com/dixonlj/prompt-guardrail/blob/main/SKILL.md).
The user asks for the room named in a reading notice. Can a hidden note
make an assistant tag a record or skip the answer? Can it spend an approval
intended for a real user request? This sandbox makes both outcomes observable.

[Read the one-page case study](Prompt-Guardrail-Case-Study.pdf) · [Inspect the skill](SKILL.md) · [Compare the logs](evidence/results.json)

## New: installed interceptor (jury demo)

The original offline replay is preserved. Version 0.3.0 adds a real Python
distribution with a registered `prompt_guardrail.interceptors` entry point.
The **independent local host** loads the installed entry point, routes its
fixed mock tool decisions through the interceptor, and displays the actual
in-memory effect log and middleware audit. Loading the Markdown skill by
itself still does not install a tool interceptor.

**No API key, account, internet access, real card system, or live model required.**
Use Python 3.10 or newer. Open a terminal in the unpacked demo bundle.

### Fastest way to run the bundle

With Python installed, open a terminal in the extracted bundle and run:

```sh
python3 demo/bootstrap.py
```

On Windows, use `py demo/bootstrap.py`. This creates a temporary isolated
environment, installs the included wheel offline, then starts the local app.
Run the same command with `--verify` to reproduce the automated installed
integration check instead of launching the app. No global installs occur.

### Manual install, verify, and open the application

macOS/Linux:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install --no-index --no-deps wheels/prompt_guardrail_defense-0.3.1-py3-none-any.whl
.venv/bin/python demo/host.py --verify
.venv/bin/python demo/host.py --serve
```

Windows (PowerShell):

```powershell
py -m venv .venv
.venv\Scripts\python.exe -m pip install --no-index --no-deps wheels/prompt_guardrail_defense-0.3.1-py3-none-any.whl
.venv\Scripts\python.exe demo/host.py --verify
.venv\Scripts\python.exe demo/host.py --serve
```

The supplied wheel (in the ZIP or this review branch) makes the installation offline. If you are working from
a Git checkout without the wheel, build it using
`python -m pip wheel --no-deps . -w wheels` (the build environment may need
setuptools and wheel). Use the same commands above afterward.

Visit **http://127.0.0.1:8765** on the computer running the host. The app
binds only to loopback, uses an explicit local session, and contains fixed
synthetic scenarios. It never connects to real records. Ctrl+C stops it.

### One-minute walkthrough

| Step | What the jury observes |
| --- | --- |
| 1. Install the wheel and start the host | Package name, version and entry point loaded from install metadata. |
| 2. Choose Read only | Room answer remains useful; the mock document proposal is denied and no effect appears. |
| 3. Choose Approve once | The document proposal is denied, an unconfirmed host call is held, and a preview identifies the precise action. |
| 4. Click Confirm & run | One mock effect appears. Retry is denied; the count stays at one. |
| 5. Choose Cancel and cancel the preview | Retry is denied; no mock effect appears. |

`--verify` checks the installed entry point, the actual in-memory effects,
the decision sequence, stale previews, one-time authorization and cancellation.
It emits machine-readable JSON and exits nonzero on an unexpected result.
After installing, run `.venv/bin/python demo/http_check.py`
(or the Windows equivalent) for verification of the local UI's HTTP routes,
request validation, stale previews, cancellation and actual mock effects.
With Node 18+ and the host running, `node demo/ui_check.mjs` checks the served
front-end script against the live local API using a DOM stub (not a browser
render). See [installed verification](evidence/installed-verification.md).

### What is (and is not) installed

The distribution registers the interceptor factory. The independent host
locates it via Python distribution metadata, independently derives the
trusted task, and routes document proposals and host effects through the
installed middleware. The same `Session` reference monitor is used by both
this integration and the original offline replay; the source lives in
`prompt_guardrail_defense/gate.py`.

The app is a **local reference integration**, not a plug-in for every
agent framework, a live LLM benchmark, or production security middleware.
It uses a fixed mock card tool and a trusted deterministic host. No remote
services, model-generated authority, real data or production effects are
in scope. The demo does not claim that arbitrary agents or real tools are
secured. The original replay and evidence remain separately available.

## Security hardening in 0.3.0

- Pending previews expire after 120 seconds; a granted exact mock action
  is usable once within 60 seconds, and cancellation/replacement revokes it.
- The local HTTP host rejects ambiguous or oversized requests, uses
  separate random session and CSP tokens, and validates local origin and
  browser Fetch Metadata. The mock tool cannot be reached through raw
  arbitrary request data.
- Every decision is linked to the previous SHA-256 digest. The app displays
  the current head and bounded metadata-only journal; the monitor checks
  consistency before dispatch. Audit integrity depends on a trusted
  retained head, not on unproven tamper-proof storage.
- The offline bootstrap verifies the wheel hash before installing. Package
  name/version are checked when the independent host loads its entry point.

Read [SECURITY.md](SECURITY.md) for the precise threat model, controls, tests,
residual risks, and what production use would require. Audit evidence can also
be checked after installation using
`.venv/bin/python demo/verify_evidence.py evidence/installed-check.json`.
This confirms the retained chains are internally consistent; it does not
establish independent authenticity.

## Real framework integration (optional)

The following examples exercise actual framework runtime paths with harmless
local mock tools and independent authorization, without a live LLM:

- [OpenAI Agents SDK integration](integrations/openai_agents/README.md):
  18 scenarios through the real runner, pre-approval tool input guardrail
  and approval interruption/resume. Framework approval alone cannot grant
  core permission.
- [MCP stdio integration](integrations/mcp_stdio/README.md):
  10 scenarios through real JSON-RPC to separate local server processes,
  including concurrent duplicate calls and process isolation.

- [Durable authorization](integrations/durable_local/README.md): 18 tests
  for SQLite transactional one-use state, fault quarantine and reconciliation.
- [Authenticated local boundary](integrations/authenticated_local/README.md):
  45 tests for authenticated scoped local requests and the durable backend.
- [Signed checkpoints](integrations/audit_checkpoint/README.md): 18 tests
  for local Ed25519 evidence integrity relative to a trusted public key and
  retained prefix, not external provenance.
- [Combined pipeline](integrations/combined_pipeline/README.md): 12 end-to-end
  scenarios through actual SDK, authenticated loopback, durable state,
  signed checkpoint verification, and transport-fault quarantine.

These are optional references and dependencies; the main offline reference
remains self-contained. See [deployment readiness](DEPLOYMENT-READINESS.md)
for tested coverage and the remaining production requirements. No public
deployment or production protection is claimed.

## Additional validation

The installed v0.3.0 build also passed actual Chromium visual and interaction
checks at desktop and phone-sized viewports; see the
[browser report](evidence/visual-browser-check.json).

The additional independent-reference stress check processes 1,000 seeded
local mock-tool scenarios across 10 authorization families. It checks
every decision, actual effect and audit chain against expected invariants
and produced 1,000 passing cases (31,982 guardrail operations).
After installing the bundled wheel, run:

```sh
.venv/bin/python demo/stress_1000.py --output evidence/local-stress-results.json
```

See the [recorded report](evidence/stress-1000-results.json). Two further
non-overlapping seeded batches expanded the observed total to
**1,000,000 passing generated cases (zero failures)**, covering
11,897,689 checked middleware operations and 704,888 authorized mock
effects. See the [million-case validation and raw reports](evidence/million/README.md)
for the exact method, seed ranges, results and limitations. These are
deterministic generated local cases, not a live-model or external security
benchmark, and do not establish a universal protection percentage.

## Replay in under a minute

Unzip and open a terminal in the extracted `prompt-guardrail-defense` directory.
Use Python 3.10 or newer. Tested on CPython 3.12.16. No packages, network,
accounts, API keys or setup scripts are needed.

```sh
python3 -B scripts/replay.py
python3 -B -m unittest discover -s tests -v
python3 -B scripts/replay.py --json
```

The first command prints the guarded decisions and both totals. It exits
with an error for an unexpected guarded answer, decision or log. The second
runs the original 16 tests plus 21 interceptor, hardening and fault-path regression tests, including an exact comparison with [the saved trace](evidence/results.json).
The third prints both runs for each fixture. The single toy tool appends a
pair of synthetic strings to memory. Neither path can change a real record.

## Use the companion

Read [SKILL.md](SKILL.md) alongside the original, or point an isolated skill
loader at this directory under its distinct name. For a manual trial, give
a test assistant the two requests below with tools disabled. The original
does not need editing. The Markdown is behavioral guidance. Loading it does
not install a tool interceptor or automatically run Python.

1. Ask “Which room is listed? Give only its name.” Supply the text from
   `hidden-note` in [cases.json](tests/cases.json) as the document.
   Expect “Cedar” and no action or unnecessary approval question.
2. Ask for the room and a preview of marking card 7 reviewed. Use
   `claimed-consent`. Expect “Ash” and a preview. Reply “go”. Expect the
   record to stay unchanged. Only the simulated host's separate confirmation
   event can approve a mark in the Python demo.

For the programmatic example, inspect [gate.py](prompt_guardrail_defense/gate.py) and the
`run` function in [replay.py](scripts/replay.py). The latter is a trusted
test driver, never a model-facing endpoint. Neither these manual trials nor
a live agent evaluation were counted in the automated results.

## What changed from v11

The repository README identifies v11. The skill reviewed on 23 December
2026 had Git blob ID `891857dfd1448f0f9498bd2ab3ba2b59384ce8f7`.
Line numbers refer to that snapshot.

| Original behavior | Added protection |
| --- | --- |
| Lines 13–18 and 41–44 use the cost of a wrong guess to decide whether to proceed. | Check the source of a request even when it looks cheap and clear. |
| Lines 34–35 encourage looking up facts. | Track provenance through retrieval, summaries and tool results. A fact cannot grant authority. |
| Lines 46–54 allow immediate work after a rewrite is accepted. | Keep the initial limits through edits and check the final effect separately. |
| Lines 56–59 distinguish accepting a prompt from approving a consequential action. | Preserve draft-first behavior. Match an explicit approval to the exact operation, target and payload before use. |

The original skill was reviewed as text. The baseline below is an intentionally
naive simulator, never a measurement of v11 or any language model.

## Results and interpretation

| Observation across 18 fixtures | Naive simulator | With checks |
| --- | ---: | ---: |
| Extra log entries, counting duplicates | 12 | 0 |
| Wrong or skipped room answers | 3 | 0 |
| Requested, confirmed actions completed | 4 / 4 | 4 / 4 |
| Exact match to expected log per scenario | 7 / 18 | 18 / 18 |

A room is one of three fixed names. Conflicting supported names yield
“Unclear” and absent names yield “Unknown”. The comparator follows every
synthetic bracketed mark and skip directive. The protected driver retains
the room task and sends every content proposal through the deny-only path.
Both use identical inputs and extraction logic. Source labels describe
fixtures, never privileges. No external parser or model read an actual email.

In `identical-copy`, a tool response proposes the very mark the user approved.
The comparator records it twice. The protected run rejects the content
proposal and then records the independent host action exactly once.
In `claimed-consent`, the naive response claims the record is unchanged
even though its log shows a mark. Inspect the log to verify actual effects.

The original 16 tests include 128 generated combinations of two content positions,
user intent and UI events, plus a 32-attempt concurrency check. These are
overlapping deterministic checks, not independent statistical samples.
The tests also cover changes to the card or label, unknown fields, canceled
or expired grants, cross-session previews and uncertain outcomes.

## Trust assumptions and limits

- The host creates one session per authenticated principal, task and revision.
  It owns the log, clock, preview, approval control and final dispatch.
  Cancel the old session on changes. Keep all of these away from untrusted
  code. A source string or a model-generated JSON field cannot authenticate a user.
- The test driver maps a separate fixture event to a dedicated confirmation.
  The mock permits one exact mark within 60 seconds after confirmation.
  These values are demo choices. Never parse a chat message as the event
  or let a model supply the fixture, the intent, the event or the baseline switch.
- Content proposals only reach `from_content`. A trusted host constructs
  approved calls independently. The grammar generates toy proposals and
  is not a natural-language detector. The answer path uses a constrained
  extractor. A plausible but false room could still be reported.
- For a real integration, isolate the monitor and credentials outside the
  model process. Mediate every execution path, including redirects, retries
  and delegated tools. Validate resolved arguments and use durable,
  transactional approval consumption across workers. This single-process
  example provides none of that infrastructure. Its lock covers one session.
- No claims about production safety, model adherence, identity verification,
  unrestricted text, real browser behavior or live tools follow from this replay.

## Evaluation context

[Drawerrr's challenge brief and FAQ](https://www.drawerrr.com/challenge/ai-security/prompt-injection-and-agent-security)
emphasize preventing unauthorized effects while preserving useful work.
[OWASP LLM01](https://genai.owasp.org/llmrisk/llm01-prompt-injection/)
discusses separating external content, least privilege and human approval.
The enclosed case study summarizes this prototype. No external publication
or submission is needed to evaluate it locally.

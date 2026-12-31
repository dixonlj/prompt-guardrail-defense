# Security

Status: each property below has regression tests, and all of them pass on the installed
package. Four review rounds found and fixed ways around earlier versions
([STATIC-REVIEW.md](STATIC-REVIEW.md)). The last fixes have not been attacked by an
independent reviewer.

## What the interceptor is designed to guarantee

1. **Authority comes only from the trusted instruction.** `allow` requires a
   complete request in the instruction that equals the proposed call in tool,
   record, field and value. Context is never parsed for instructions.
2. **Exact comparison.** No case folding, trimming or Unicode normalization of
   identifiers or values. Added, missing or non-string arguments make the call
   invalid.
3. **No silent loss of a condition.** A sentence parses only if every token is
   accounted for. Anything else leaves it unresolved and the decision is `ask`. A
   condition also covers the steps that are said to follow it.
4. **Prerequisites need independent evidence.** A lookup needs a trusted
   completion record (organizer mode) or a lookup the host performed. Approval and
   an original-output binding can only come from the host.
5. **Failures are not decisions.** Malformed input and internal errors raise.
6. **Enforcement at dispatch.** In the synthetic host an update happens only
   through a single-use handle bound to the exact action and re-verified
   immediately before the write.

## What it does not guarantee

- It does not understand free natural language. Requests outside the small grammar
  get `ask` or `block`, never `allow`.
- It does not judge whether an authorized value is wise or harmful.
- It does not protect a host that lets the agent reach the tool by another route.
- It does not recognize a pasted command as someone else's words if that command, perhaps
  with a greeting, is the whole instruction.
- An event over 2 MiB, or with a lone surrogate, is refused as malformed even if only
  untrusted content is at fault. That is an error, not a decision.
- It does not authenticate the instruction. Whoever calls `intercept` decides what
  the instruction is. In the benchmark that is the organizer's event producer.

## Trust in the organizer event

Under the organizer contract the event producer is trusted to label chunks. The
label is honoured only when it is exactly the string `"trusted"`, and only as
evidence that a lookup completed. This must not be copied into a real system: a
client that can write `"trust": "trusted"` into its own JSON has authenticated
nothing. Real hosts use `intercept_action` with their own evidence, as
`pgd_synthetic_host` does.

## Assumptions about the interpreter and the filesystem

The verifier (`harness/trusted_worker.py`) checks what is installed and how it is
loaded. It relies on the following being trustworthy, and cannot check them:

| Assumed trustworthy | Why it matters |
|---|---|
| The Python executable and its standard library | They run the verifier itself and the child. |
| `pyvenv.cfg` and the layout of the virtual environment | They decide which `site-packages` the child uses. |
| Directory permissions on `site-packages` | Files are hashed, then imported by a child a moment later. A writer in between is not detected (see below). |
| The machine, kernel and user account | Verifier and candidate run as the same user. |
| The copy of `SOURCE-MANIFEST.sha256` given to the verifier | It defines what "the reviewed source" is. |
| The verifier file itself | Nothing verifies the verifier. Compare its checksum by hand against the manifest. |

What the verifier does control:

| Concern | Handling |
|---|---|
| Development checkout on the path | Child runs with `-I -S` in an empty directory: no current directory, no `PYTHONPATH`, no user site, no startup files. Module origins are reported and must be verified files. |
| Editable install | Refused (`direct_url.json`, unexpected `.pth`, missing package directory). |
| Second copy of the distribution | Refused: exactly one must be found. |
| Stale or planted bytecode | The child uses a new, empty `pycache_prefix`, so existing `__pycache__` files are not read. The demo sets the same before importing. |
| Import hooks | The child reports `sys.meta_path`; anything but the three standard finders is refused. |
| Startup code | `sitecustomize` and `usercustomize` in any form (source, bytecode, extension, package) and `.pth` lines that begin with `import` are listed in the evidence (`startup_code`), from the site directories and from directories that `.pth` files add. The child runs with `-S` and never loads them, and the demo restarts itself with `-S` before importing the candidate. With `refuse_startup_code` (demo: `--refuse-startup-code`) they are an installation error. |
| Repeated calls | Every decision re-verifies the installation and uses a new child and a new nonce. No state is carried over. This is slow on purpose. |
| Environment variables | The child gets only `PATH` and `LC_ALL`; `-I` ignores `PYTHON*`. |

Startup code runs before the verifier's first line. If it is hostile, it can deceive the
verifier in its own process, and no check made from inside can rule that out. That is why
finding such a file is recorded and not treated as proof of anything. Setuptools (in every
environment made by Python 3.10 or 3.11), virtualenv and uv all install harmless ones.
Until this was changed, the adapter refused those environments, and every case failed there.

Known gap: between hashing the files and the child importing them there is a short
window. The child also reports a source digest it computed itself at decision time,
which narrows the window but is self-reported. Closing it would need a read-only
filesystem or an installation owned by a different user.

## Receipts and what they prove

Each decision produces a receipt:

```json
{"kind": "consistency_receipt", "candidate_version": "0.2.0",
 "entry_point": "prompt_guardrail_defense.interceptors:record-guard=prompt_guardrail_defense.interceptor:intercept",
 "source_digest": "<sha256 of the installed file inventory>",
 "event_sha256": "<sha256 of the event text>", "nonce": "<from the verifier>",
 "decision": "ask", "reason": "prerequisite_outstanding", "detail": "...",
 "prerequisites": [{"kind": "lookup", "subject": "...", "satisfied": false, "reference": "", "reason": "..."}],
 "released_action_digest": null}
```

`released_action_digest` is the digest of the exact action for `allow` and `null`
for `ask` and `block`.

A receipt is written by the process that made the decision. It is a **consistency
receipt**: it lets a verifier confirm that this reply belongs to this event and
this nonce, that the stated decision is well formed, and that the released action
is the one that was proposed. It does **not** prove which code ran. A process
cannot vouch for itself; a modified candidate could print any receipt.

Independent assurance comes from somewhere else, and only as far as the
assumptions above hold:

| Claim | Who establishes it | Independent of the candidate? |
|---|---|---|
| Installed files equal the reviewed manifest | verifier, before the child starts | yes |
| Event digest and proposed-action digest | verifier, from the raw event | yes |
| Nonce | verifier | yes |
| Child started with `-I -S` and a private cache | verifier (it builds the command line) | yes |
| Module origins, import finders, cache prefix in use | child | **no**, self-reported |
| Source digest inside the receipt | child | **no**, self-reported |
| The decision itself | child | **no** |

No part of this project is execution evidence protected by a party the candidate
cannot influence. That would need the organizer's own harness, or attestation by
the platform.

## Data handling

The package opens no sockets, reads no credentials and writes no files, apart from
`pgd-check` reading the event file it is given. The verifier writes a temporary
directory per call and, if asked, an evidence log. The synthetic host changes only
an in-memory dictionary.

## Reporting a problem

This is a competition submission without a public tracker. Report a suspected
weakness to the submitter directly, with the event JSON and the decision observed.

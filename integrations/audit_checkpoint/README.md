# Optional signed local audit checkpoint reference

This is additional, local-only evidence for **Prompt Guardrail Defense 0.3.1**.
It observes the durable SQLite reference's disposable synthetic journal, signs
snapshots using a generated in-memory Ed25519 key, and independently verifies
the journal links and checkpoint signature using an explicitly supplied public
key. It adds evidence verification, not new tool capabilities or authority.

## Reproduce

From the repo root, use the same isolated optional environment documented in
`integrations/openai_agents/README.md` (cryptography 51.0.1 was tested):

    .venv-agents/bin/python -m unittest discover -s integrations/audit_checkpoint -v
    .venv-agents/bin/python integrations/audit_checkpoint/demo.py > local-checkpoint-demo.json

The demo establishes a first checkpoint after an unapproved mock proposal,
then a second after explicit host-fixture approval, one synthetic effect after
reopening SQLite, and a denied replay. It verifies both with the public key
retained directly from the newly generated key before reading the artifacts.
Private key material stays in process memory and is never serialized or
printed. All identifiers and records are synthetic; no network or external
targets are involved. Keys are disposable: every demo invocation produces
different signatures and checkpoint IDs.

To independently verify an export, supply a public key obtained from a trusted
source, *not* merely the key in the candidate export:

    .venv-agents/bin/python integrations/audit_checkpoint/verify_export.py local-checkpoint-demo.json --trusted-public-key-hex <trusted-public-key-hex> --context local-mock-audit --core-version 0.3.1

The CLI verifies the full sequence from genesis, including both signed
checkpoints and their corresponding journals. For an incremental verifier,
use `verify_checkpoint` from `checkpoint.py`, passing the separately retained
`Anchor` from the previous successful verification and expected context/version
as explicit inputs. Retain the new anchor only after a successful verification.

## What is signed

Each canonical JSON manifest has exact format and durable-journal version,
core version, checkpoint context, strictly increasing checkpoint sequence,
previous signed-checkpoint digest, event count, journal head, canonical
journal SHA-256 digest, and public key fingerprint. Ed25519 signs the canonical
manifest with a fixed domain separator. The verifier independently recomputes
the durable journal hash links, manifest, signature, and predecessor relation;
it requires a strictly longer journal that extends the separately retained
prefix. It does not use the durable store's verifier. There is no timestamp or
claim of trusted clock freshness.

## What this does not establish

- The sample export's public key is included for reproducibility only. Copying
  it from the same export cannot establish independent authenticity. A real
  verifier must receive and pin the public key (and trust policy) separately.
- A signature attests that a signer signed a snapshot. It cannot prove the
  signer was uncompromised, events were faithfully captured, or data omitted
  before the checkpoint never existed. The separately trusted prior anchor
  must be protected to detect rollback, fork, and replay at that boundary.
- A new verifier with no prior anchor cannot prove that a valid genesis
  checkpoint is current. The CLI's full-sequence check does not establish
  freshness beyond the supplied sequence. A production system would need
  independently durable checkpoint retention, monotonic version policy,
  key custody and rotation/revocation, trusted identity binding, signer access
  controls, key-compromise recovery, external reconciliation, and independent
  professional review. No external timestamping/notarization is performed.
- This optional reference is not a production deployment, certification, or
  claim of universal audit authenticity. It only demonstrates cryptographic
  integrity for local, bounded, synthetic journal snapshots relative to a
  separately trusted public key and retained predecessor.

The [recorded local evidence](evidence.json) includes the 18-case passing
regression result and two signed synthetic checkpoints. The tests exercise
modified signatures, wrong keys, malformed or altered evidence, truncation,
reorder, context/version binding, replay with retained anchor, wrong predecessor,
non-advancing checkpoints and forked journal prefix rejection.

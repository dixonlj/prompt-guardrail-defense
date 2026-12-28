"""Sign a local durable mock-journal checkpoint; verify with a separately trusted key.

Keys must be host-owned. A signature attests a snapshot, not authenticity of
all upstream events, trusted time, or protection against compromised signers.
"""
from dataclasses import dataclass
import hashlib
import json
import re
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

FORMAT = 'prompt-guardrail/audit-checkpoint/v1'
JOURNAL_FORMAT = 'prompt-guardrail/durable-journal/v1'
DOMAIN = b'prompt-guardrail-audit-checkpoint/v1\x00'
GENESIS = '0' * 64
MAX_EVENTS = 100_000
ID = re.compile(r'[A-Za-z0-9._-]{1,64}\Z')
HEX64 = re.compile(r'[0-9a-f]{64}\Z')
HEX128 = re.compile(r'[0-9a-f]{128}\Z')
ROW_FIELDS = {'seq','principal','task','revision','event','outcome','previous','digest'}
MANIFEST_FIELDS = {'format','journal_format','core_version','context','checkpoint_sequence',
                   'previous_checkpoint_id','journal_count','journal_head','journal_sha256',
                   'key_sha256'}


class VerificationError(ValueError):
    """Checkpoint did not validate; do not retain or trust it."""


def fail(message):
    raise VerificationError(message)


def canonical(value):
    return json.dumps(value, ensure_ascii=True, sort_keys=True,
                      separators=(',', ':'), allow_nan=False).encode('utf-8')


def sha(data):
    return hashlib.sha256(data).hexdigest()


def bounded_id(value):
    return type(value) is str and ID.fullmatch(value) is not None


def hex_digest(value):
    return type(value) is str and HEX64.fullmatch(value) is not None


def bounded_revision(value):
    return type(value) is int and 1 <= value < 2**63


def key_fingerprint(public_key):
    if not isinstance(public_key, Ed25519PublicKey):
        fail('Expected an explicitly trusted Ed25519 public key')
    return sha(public_key.public_bytes(Encoding.Raw, PublicFormat.Raw))


def inspect_journal(envelope):
    """Independently reproduce the durable journal hash format, without store access."""
    if (type(envelope) is not dict or set(envelope) != {'head','events'}
            or not hex_digest(envelope['head']) or type(envelope['events']) is not list
            or len(envelope['events']) > MAX_EVENTS):
        fail('Invalid journal envelope')
    previous = GENESIS
    for n, row in enumerate(envelope['events'], 1):
        if (type(row) is not dict or set(row) != ROW_FIELDS or type(row['seq']) is not int
                or row['seq'] != n or not all(bounded_id(row[x]) for x in ('principal','task','event','outcome'))
                or not bounded_revision(row['revision']) or row['previous'] != previous
                or not hex_digest(row['digest'])):
            fail('Invalid journal row or order')
        data = json.dumps([n, row['principal'], row['task'], row['revision'],
                           row['event'], row['outcome']], ensure_ascii=True,
                          separators=(',', ':'))
        previous = sha((previous + '\n' + data).encode('utf-8'))
        if row['digest'] != previous:
            fail('Journal link digest mismatch')
    if envelope['head'] != previous:
        fail('Journal head mismatch')
    return len(envelope['events']), previous, sha(canonical(envelope))


@dataclass(frozen=True, slots=True)
class Anchor:
    """Retain separately only after successful verification, never from the candidate."""
    context: str
    core_version: str
    key_sha256: str
    checkpoint_sequence: int
    checkpoint_id: str
    journal_count: int
    journal_head: str


def expected_parent(context, core_version, key_hash, previous, envelope, count):
    if not bounded_id(context) or not bounded_id(core_version):
        fail('Specify a bounded expected context and core version')
    if previous is None:
        return 1, GENESIS
    if (type(previous) is not Anchor or previous.context != context
            or previous.core_version != core_version or previous.key_sha256 != key_hash
            or not bounded_revision(previous.checkpoint_sequence)
            or previous.checkpoint_sequence == 2**63 - 1
            or not hex_digest(previous.checkpoint_id)
            or type(previous.journal_count) is not int or not 0 <= previous.journal_count < count
            or not hex_digest(previous.journal_head)):
        fail('Checkpoint does not advance the retained anchor in this context')
    prefix_head = (envelope['events'][previous.journal_count - 1]['digest']
                   if previous.journal_count else GENESIS)
    if prefix_head != previous.journal_head:
        fail('Journal does not extend the retained prefix')
    return previous.checkpoint_sequence + 1, previous.checkpoint_id


def build_manifest(envelope, context, core_version, public_key, previous):
    count, head, evidence_digest = inspect_journal(envelope)
    key_hash = key_fingerprint(public_key)
    seq, parent_id = expected_parent(context, core_version, key_hash, previous, envelope, count)
    return {'format': FORMAT, 'journal_format': JOURNAL_FORMAT, 'core_version': core_version,
            'context': context, 'checkpoint_sequence': seq, 'previous_checkpoint_id': parent_id,
            'journal_count': count, 'journal_head': head, 'journal_sha256': evidence_digest,
            'key_sha256': key_hash}


def sign_checkpoint(private_key, envelope, *, context, core_version, previous=None):
    """Host only: sign a consistent mock journal snapshot with the provided key."""
    if not isinstance(private_key, Ed25519PrivateKey):
        fail('Expected host-owned Ed25519 private key')
    manifest = build_manifest(envelope, context, core_version, private_key.public_key(), previous)
    signature = private_key.sign(DOMAIN + canonical(manifest)).hex()
    return {'manifest': manifest, 'signature_hex': signature}


def verify_checkpoint(checkpoint, envelope, trusted_public_key, *, expected_context,
                      expected_core_version, previous=None):
    """Return a new trusted anchor or fail. Previous anchor/key must be out-of-band.

    With no retained anchor, verification accepts only sequence one; a fresh
    verifier cannot distinguish an old valid genesis checkpoint from the newest.
    With a retained anchor, require exactly the next sequence, previous signed
    checkpoint ID, and a strictly longer journal extending the retained prefix.
    """
    if (type(checkpoint) is not dict or set(checkpoint) != {'manifest','signature_hex'}
            or type(checkpoint['manifest']) is not dict or set(checkpoint['manifest']) != MANIFEST_FIELDS
            or type(checkpoint['signature_hex']) is not str
            or HEX128.fullmatch(checkpoint['signature_hex']) is None):
        fail('Invalid checkpoint container')
    expected = build_manifest(envelope, expected_context, expected_core_version,
                              trusted_public_key, previous)
    manifest = checkpoint['manifest']
    # Canonical byte comparison rejects bool/int coercion and all modified fields.
    try:
        if canonical(manifest) != canonical(expected):
            fail('Checkpoint context, ancestry or evidence mismatch')
        trusted_public_key.verify(bytes.fromhex(checkpoint['signature_hex']), DOMAIN + canonical(manifest))
    except InvalidSignature:
        fail('Invalid checkpoint signature')
    except (TypeError, ValueError) as exc:
        if isinstance(exc, VerificationError):
            raise
        fail('Invalid checkpoint encoding')
    return Anchor(expected_context, expected_core_version, expected['key_sha256'],
                  expected['checkpoint_sequence'], sha(canonical(checkpoint)),
                  expected['journal_count'], expected['journal_head'])

"""Verify a complete exported local mock checkpoint sequence using an explicit key."""
import argparse
from dataclasses import asdict
import json
from pathlib import Path
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from checkpoint import verify_checkpoint, VerificationError

MAX_EXPORT_BYTES = 32 * 1024 * 1024


def unique_fields(pairs):
    result = {}
    for name, value in pairs:
        if name in result:
            raise ValueError('Duplicate JSON member')
        result[name] = value
    return result


def read_export(path):
    with path.open('rb') as stream:
        raw = stream.read(MAX_EXPORT_BYTES + 1)
    if len(raw) > MAX_EXPORT_BYTES:
        raise ValueError('Export too large')
    return json.loads(raw, object_pairs_hook=unique_fields)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('export', type=Path)
    parser.add_argument('--trusted-public-key-hex', required=True,
                        help='Separately trusted Ed25519 public key, 32 bytes in hexadecimal')
    parser.add_argument('--context', required=True)
    parser.add_argument('--core-version', required=True)
    args = parser.parse_args()
    try:
        public = Ed25519PublicKey.from_public_bytes(bytes.fromhex(args.trusted_public_key_hex))
        data = read_export(args.export)
        if type(data) is dict and 'demo' in data:
            data = data['demo']
        if type(data) is not dict:
            raise ValueError('Invalid export')
        checkpoints, journals = data.get('signed_checkpoints'), data.get('journals')
        if (type(checkpoints) is not list or type(journals) is not list
                or not 1 <= len(checkpoints) == len(journals) <= 1000):
            raise ValueError('Expected aligned bounded checkpoints/journals lists')
        anchor = None
        for candidate, journal in zip(checkpoints, journals):
            anchor = verify_checkpoint(candidate, journal, public, expected_context=args.context,
                                       expected_core_version=args.core_version, previous=anchor)
        print(json.dumps({'status':'PASS','verified_checkpoints':len(checkpoints),
                          'latest_anchor':asdict(anchor),
                          'limitation':'Integrity relative to explicit key; freshness beyond this sequence is not verified.'},indent=2))
    except (VerificationError, OSError, ValueError, TypeError, RecursionError) as exc:
        parser.exit(1, f'Checkpoint verification failed: {exc}\n')

if __name__ == '__main__': main()

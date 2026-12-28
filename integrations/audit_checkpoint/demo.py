"""Two local, disposable signed checkpoints; only public audit evidence is printed."""
from dataclasses import asdict
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from checkpoint import sign_checkpoint, verify_checkpoint, VerificationError

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'durable_local'))
from durable import DurableStore

KEY = ('demo-principal', 'reading-notice', 1)
CALL = {'tool':'mark','card':'card-7','label':'reviewed'}
CTX = 'local-mock-audit'
VERSION = '0.3.1'


def main():
    private_key = Ed25519PrivateKey.generate()
    # In a real system the public key and prior anchor come from an independent
    # trust source. Here, explicitly retain them before reading either artifact.
    trusted = private_key.public_key()
    with TemporaryDirectory(prefix='checkpoint-local-') as directory:
        path = Path(directory) / 'mock.db'
        host = DurableStore(path)
        host.register_task(*KEY, ('card-7','reviewed'))
        if host.tool(*KEY).dispatch(CALL) != 'hold_approval':
            raise RuntimeError('Unapproved fixture effect was not held')
        one = host.audit_envelope()
        first = sign_checkpoint(private_key, one, context=CTX, core_version=VERSION)
        anchor_one = verify_checkpoint(first, one, trusted, expected_context=CTX, expected_core_version=VERSION)
        if not host.approve(host.preview(*KEY), True):
            raise RuntimeError('Trusted fixture confirmation failed')
        restarted = DurableStore(path)
        if restarted.tool(*KEY).dispatch(CALL) != 'recorded':
            raise RuntimeError('Approved fixture effect was not recorded')
        if restarted.tool(*KEY).dispatch(CALL) != 'deny_closed':
            raise RuntimeError('Repeat fixture effect was not denied')
        two = restarted.audit_envelope()
        second = sign_checkpoint(private_key, two, context=CTX, core_version=VERSION, previous=anchor_one)
        anchor_two = verify_checkpoint(second, two, trusted, expected_context=CTX, expected_core_version=VERSION, previous=anchor_one)
        try:
            verify_checkpoint(first, one, trusted, expected_context=CTX, expected_core_version=VERSION, previous=anchor_two)
        except VerificationError:
            replay_denied = True
        else:
            raise AssertionError('Earlier checkpoint replay accepted')
        if restarted.status(*KEY)['effect_count'] != 1:
            raise RuntimeError('Expected exactly one mock effect')
        print(json.dumps({'status':'PASS','scope':'generated local mock audit; not externally anchored',
                          'first':asdict(anchor_one),'second':asdict(anchor_two),
                          'signed_checkpoints':[first,second],
                          'trusted_demo_public_key_hex':trusted.public_bytes(Encoding.Raw,PublicFormat.Raw).hex(),
                          'journals':[one,two], 'historical_checkpoint_replay_denied':replay_denied,
                          'synthetic_effect_count':restarted.status(*KEY)['effect_count']},indent=2))

if __name__ == '__main__':
    main()

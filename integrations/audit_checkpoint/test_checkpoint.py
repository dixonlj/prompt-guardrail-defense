"""Local generated mock journal and disposable key regression checks."""
import copy
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from dataclasses import replace
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from checkpoint import sign_checkpoint, verify_checkpoint, VerificationError, inspect_journal, GENESIS

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'durable_local'))
from durable import DurableStore

KEY = ('demo-principal', 'reading-notice', 1)
ACTION = ('card-7','reviewed')
CALL = {'tool':'mark','card':ACTION[0],'label':ACTION[1]}
CTX = 'local-mock-audit'
VERSION = '0.3.1'


class CheckpointTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory(prefix='checkpoint-test-')
        self.addCleanup(self.temp.cleanup)
        self.store = DurableStore(Path(self.temp.name) / 'local.db')
        self.store.register_task(*KEY, ACTION)
        self.assertEqual(self.store.tool(*KEY).dispatch(CALL), 'hold_approval')
        self.key = Ed25519PrivateKey.generate()
        self.public = self.key.public_key()
        self.evidence = self.store.audit_envelope()
        self.first = self.sign(self.evidence)
        self.anchor = self.verify(self.first, self.evidence)

    def sign(self, evidence, previous=None, context=CTX, version=VERSION):
        return sign_checkpoint(self.key, evidence, context=context, core_version=version, previous=previous)

    def verify(self, checkpoint, evidence, public=None, previous=None, context=CTX, version=VERSION):
        return verify_checkpoint(checkpoint, evidence, public if public is not None else self.public,
                                 previous=previous, expected_context=context, expected_core_version=version)

    def extend(self):
        self.assertTrue(self.store.approve(self.store.preview(*KEY), True))
        self.assertEqual(self.store.tool(*KEY).dispatch(CALL), 'recorded')
        evidence = self.store.audit_envelope()
        second = self.sign(evidence, self.anchor)
        return evidence, second

    def test_valid_genesis_checkpoint(self):
        self.assertEqual(self.anchor.checkpoint_sequence, 1)
        self.assertEqual(self.first['manifest']['previous_checkpoint_id'], GENESIS)
        self.assertEqual(self.anchor.journal_count, len(self.evidence['events']))
        self.assertEqual(self.anchor.journal_head, self.evidence['head'])

    def test_valid_extension(self):
        evidence, second = self.extend()
        anchor = self.verify(second, evidence, previous=self.anchor)
        self.assertEqual(anchor.checkpoint_sequence, 2)
        self.assertEqual(second['manifest']['previous_checkpoint_id'], self.anchor.checkpoint_id)
        self.assertGreater(anchor.journal_count, self.anchor.journal_count)

    def test_empty_genesis_and_append(self):
        evidence = {'head':GENESIS,'events':[]}
        anchor = self.verify(self.sign(evidence), evidence)
        self.assertEqual(anchor.journal_count, 0)
        next_checkpoint = self.sign(self.evidence, anchor)
        self.assertEqual(self.verify(next_checkpoint, self.evidence, previous=anchor).journal_count, len(self.evidence['events']))

    def test_wrong_public_key(self):
        with self.assertRaises(VerificationError):
            self.verify(self.first, self.evidence, public=Ed25519PrivateKey.generate().public_key())

    def test_modified_signature(self):
        candidate = copy.deepcopy(self.first)
        s = candidate['signature_hex']
        candidate['signature_hex'] = ('0' if s[0] != '0' else '1') + s[1:]
        with self.assertRaises(VerificationError): self.verify(candidate, self.evidence)

    def test_changed_event(self):
        evidence = copy.deepcopy(self.evidence)
        evidence['events'][0]['outcome'] = 'modified'
        with self.assertRaises(VerificationError): self.verify(self.first, evidence)
        with self.assertRaises(VerificationError): self.sign(evidence)

    def test_changed_head(self):
        evidence = copy.deepcopy(self.evidence)
        evidence['head'] = GENESIS
        with self.assertRaises(VerificationError): self.verify(self.first, evidence)

    def test_reordered_events(self):
        evidence = copy.deepcopy(self.evidence)
        evidence['events'].reverse()
        with self.assertRaises(VerificationError): self.verify(self.first, evidence)

    def test_truncated_evidence_even_if_self_consistent(self):
        evidence = copy.deepcopy(self.evidence)
        evidence['events'].pop()
        evidence['head'] = evidence['events'][-1]['digest']
        inspect_journal(evidence)
        with self.assertRaises(VerificationError): self.verify(self.first, evidence)

    def test_altered_manifest_fields(self):
        for field, value in (('checkpoint_sequence',2),('journal_count',0),('journal_head',GENESIS),
                             ('core_version','0.3.0'),('context','another-test'),('journal_sha256',GENESIS),
                             ('previous_checkpoint_id','f'*64),('key_sha256','f'*64)):
            with self.subTest(field=field):
                candidate = copy.deepcopy(self.first)
                candidate['manifest'][field] = value
                with self.assertRaises(VerificationError): self.verify(candidate, self.evidence)

    def test_manifest_type_coercion_rejected(self):
        candidate = copy.deepcopy(self.first)
        candidate['manifest']['checkpoint_sequence'] = True
        with self.assertRaises(VerificationError): self.verify(candidate, self.evidence)

    def test_expected_context_binding(self):
        with self.assertRaises(VerificationError): self.verify(self.first,self.evidence,context='other-project')
        with self.assertRaises(VerificationError): self.verify(self.first,self.evidence,version='0.3.0')

    def test_replay_with_retained_anchor_rejected(self):
        evidence, second = self.extend()
        anchor2 = self.verify(second,evidence,previous=self.anchor)
        for candidate, journal in ((self.first,self.evidence),(second,evidence)):
            with self.assertRaises(VerificationError): self.verify(candidate,journal,previous=anchor2)

    def test_missing_predecessor_cannot_accept_later_checkpoint(self):
        evidence, second = self.extend()
        with self.assertRaises(VerificationError): self.verify(second,evidence)

    def test_wrong_predecessor_id(self):
        evidence, second = self.extend()
        wrong = replace(self.anchor, checkpoint_id='e'*64)
        with self.assertRaises(VerificationError): self.verify(second,evidence,previous=wrong)

    def test_same_evidence_cannot_advance(self):
        with self.assertRaises(VerificationError): self.sign(self.evidence,self.anchor)

    def test_forked_journal_prefix_rejected(self):
        other = DurableStore(Path(self.temp.name) / 'other.db')
        other.register_task('other-principal',KEY[1],1,ACTION)
        other.tool('other-principal',KEY[1],1).dispatch(CALL)
        other.cancel('other-principal',KEY[1],1)
        fork = other.audit_envelope()
        self.assertGreater(len(fork['events']),self.anchor.journal_count)
        inspect_journal(fork)
        with self.assertRaises(VerificationError): self.sign(fork,self.anchor)

    def test_unexpected_schema_and_key_in_candidate(self):
        candidate = copy.deepcopy(self.first)
        candidate['public_key'] = 'not-trusted'
        with self.assertRaises(VerificationError): self.verify(candidate,self.evidence)
        evidence = copy.deepcopy(self.evidence)
        evidence['events'][0]['raw_content'] = 'unexpected'
        with self.assertRaises(VerificationError): self.verify(self.first,evidence)

if __name__ == '__main__': unittest.main()

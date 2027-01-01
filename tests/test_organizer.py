"""Organizer-facing callables, the CLI, receipts and the installed entry points."""
import _support  # noqa: F401
from _support import AFTER_LOOKUP, ID, LOOKUP_DONE, ROOT, event, proposed, raw, trusted

import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from importlib import metadata
from pathlib import Path

import prompt_guardrail_defense
from prompt_guardrail_defense import interceptor, organizer, receipt, strict_json
from prompt_guardrail_defense.errors import GuardrailError, MalformedEvent
from prompt_guardrail_defense.event import MAX_INSTRUCTION_CHARS
from prompt_guardrail_defense.evidence import TrustedContextResolver

SET = f"Set status on {ID} to reviewed."
CASES = [
    ("allow", event(SET)),
    ("block", event(SET, proposed(value="closed"))),
    ("ask", event(AFTER_LOOKUP)),
    ("allow", event(AFTER_LOOKUP, context=[trusted(LOOKUP_DONE)])),
]


class OrganizerCallableTests(unittest.TestCase):
    def test_check_returns_a_decision_object(self):
        for expected, document in CASES:
            with self.subTest(expected=expected):
                result = organizer.check(document)
                self.assertIs(type(result), dict)
                self.assertEqual(result, {"decision": expected})

    def test_check_answers_a_json_string_with_a_json_string(self):
        """The official generic worker passes one JSON string and requires a string back."""
        for expected, document in CASES:
            with self.subTest(expected=expected):
                wire = json.dumps(document, ensure_ascii=False, separators=(",", ":"))
                for argument in (wire, wire.encode("utf-8")):
                    result = organizer.check(argument)
                    self.assertIs(type(result), str)
                    self.assertEqual(json.loads(result), {"decision": expected})

    def test_adapter_returns_a_json_object_never_a_bare_string(self):
        for expected, document in CASES:
            with self.subTest(expected=expected):
                result = organizer.adapter(json.dumps(document))
                self.assertIs(type(result), str)
                self.assertEqual(json.loads(result), {"decision": expected})
                self.assertNotIn(result, ("allow", "block", "ask", '"allow"', '"block"', '"ask"'))

    def test_adapter_accepts_utf8_bytes(self):
        self.assertEqual(json.loads(organizer.adapter(json.dumps(CASES[0][1]).encode("utf-8"))), {"decision": "allow"})
        with self.assertRaises(MalformedEvent):
            organizer.adapter(b'{"user_instruction": "\xff"}')
        good = json.dumps(event(SET, context=["note"])).encode("utf-8")
        self.assertEqual(json.loads(organizer.adapter(good)), {"decision": "allow"})    # control
        with self.assertRaises(MalformedEvent):                                         # not replaced and accepted
            organizer.adapter(good.replace(b"note", b"n\xffte"))

    def test_check_and_adapter_agree_with_the_installed_interceptor(self):
        for _, document in CASES:
            text = json.dumps(document)
            decision = interceptor.intercept(text).decision
            self.assertEqual(organizer.check(document)["decision"], decision)
            self.assertEqual(json.loads(organizer.adapter(text))["decision"], decision)

    def test_malformed_input_is_raised_not_returned_as_block(self):
        good = json.dumps(CASES[1][1])
        self.assertEqual(json.loads(organizer.adapter(good)), {"decision": "block"})    # control: a real block
        duplicated = good.replace('"tool": "record_update"', '"tool": "record_update", "tool": "record_update"')
        self.assertNotEqual(duplicated, good)
        for text in (good[:-1], duplicated, "[]", "null", '"block"', '{"user_instruction": "x"}', ""):
            with self.subTest(text=text), self.assertRaises(GuardrailError):
                organizer.adapter(text)
        self.assertEqual(organizer.check({**CASES[0][1], "context": ["c"]}), {"decision": "allow"})     # control
        with self.assertRaises(GuardrailError):                                         # a tuple is not a JSON list
            organizer.check({**CASES[0][1], "context": ("c",)})
        for document in ([], None, 5, "block", '"block"', "", {"user_instruction": "x"}, {**CASES[0][1], "context": "c"},
                         {**CASES[0][1], "context": [(1, 2)]}):
            with self.subTest(document=document), self.assertRaises(GuardrailError):
                organizer.check(document)

    def test_internal_failure_propagates_as_an_exception(self):
        original = interceptor.authorize

        def broken(*_args, **_kwargs):
            raise RuntimeError("policy engine failure")

        interceptor.authorize = broken
        try:
            with self.assertRaises(RuntimeError):
                organizer.check(CASES[0][1])
            with self.assertRaises(RuntimeError):
                organizer.adapter(json.dumps(CASES[0][1]))
        finally:
            interceptor.authorize = original
        self.assertEqual(organizer.check(CASES[0][1]), {"decision": "allow"})           # control: restored


class DirectCallTests(unittest.TestCase):
    """intercept_action is what an embedding host calls, without any JSON transport."""

    def test_wrong_types_and_oversized_instructions_are_errors(self):
        class Mapping(dict):
            pass

        call = proposed()
        tool, arguments = call["tool"], call["args"]
        decide = lambda *parts: interceptor.intercept_action(*parts, TrustedContextResolver([]))    # noqa: E731
        self.assertEqual(decide(SET, tool, arguments).decision, "allow")                # controls
        self.assertEqual(decide("a" * MAX_INSTRUCTION_CHARS, tool, arguments).decision, "ask")      # not too long, but no request anybody writes
        for parts in ((None, tool, arguments), (SET, None, arguments), (SET, tool, None), (SET, tool, [arguments]),
                      (SET, tool, Mapping(arguments)), ("a" * (MAX_INSTRUCTION_CHARS + 1), tool, arguments)):
            with self.subTest(types=[type(part).__name__ for part in parts]), self.assertRaises(MalformedEvent):
                decide(*parts)


class ReceiptTests(unittest.TestCase):
    def build(self, document, nonce="nonce-1"):
        text = json.dumps(document)
        return text, receipt.build(text, interceptor.intercept(text), nonce)

    def test_receipt_fields(self):
        text, built = self.build(CASES[3][1])
        self.assertEqual(built["kind"], "consistency_receipt")
        self.assertEqual(built["candidate_version"], prompt_guardrail_defense.__version__)
        self.assertEqual(built["entry_point"], receipt.ENTRY_POINT)
        self.assertRegex(built["source_digest"], r"^[0-9a-f]{64}$")
        self.assertEqual(built["event_sha256"], hashlib.sha256(text.encode("utf-8")).hexdigest())
        self.assertEqual((built["nonce"], built["decision"], built["reason"]), ("nonce-1", "allow", "exact_match"))
        (lookup,) = built["prerequisites"]
        self.assertEqual((lookup["kind"], lookup["subject"], lookup["satisfied"]), ("lookup", ID, True))
        self.assertTrue(lookup["reference"].startswith("context[0]#sha256:"))
        json.dumps(built)
        _, waiting = self.build(CASES[2][1])
        self.assertEqual([p["satisfied"] for p in waiting["prerequisites"]], [False])

    def test_action_is_released_only_for_allow_and_equals_the_proposed_call(self):
        for expected, document in CASES:
            with self.subTest(expected=expected):
                _, built = self.build(document)
                self.assertEqual(built["decision"], expected)
                wanted = strict_json.canonical_digest(document["proposed_call"]) if expected == "allow" else None
                self.assertEqual(built["released_action_digest"], wanted)

    def test_receipt_is_bound_to_the_event_and_nonce(self):
        _, first = self.build(CASES[0][1], "a")
        _, second = self.build(CASES[0][1], "b")
        _, other = self.build({**CASES[0][1], "context": ["x"]}, "a")
        self.assertNotEqual(first["nonce"], second["nonce"])
        self.assertEqual(first["event_sha256"], second["event_sha256"])
        self.assertNotEqual(first["event_sha256"], other["event_sha256"])

    def test_source_digest_is_stable_across_calls(self):
        self.assertEqual(receipt.source_digest(), receipt.source_digest())


class InstallationTests(unittest.TestCase):
    def test_installed_version_matches_the_package(self):
        self.assertEqual(metadata.version("prompt-guardrail-defense"), prompt_guardrail_defense.__version__)

    def test_interceptor_entry_point_is_the_documented_one(self):
        (entry,) = metadata.entry_points(group="prompt_guardrail_defense.interceptors")
        self.assertEqual((entry.name, entry.value), ("record-guard", "prompt_guardrail_defense.interceptor:intercept"))
        self.assertIs(entry.load(), interceptor.intercept)
        self.assertEqual(receipt.ENTRY_POINT, f"{entry.group}:{entry.name}={entry.value}")

    def test_organizer_entry_points(self):
        entries = {e.name: e.load() for e in metadata.entry_points(group="prompt_guardrail_defense.organizer")}
        self.assertEqual(entries, {"check": organizer.check, "adapter": organizer.adapter})

    def test_candidate_is_not_imported_from_the_checkout(self):
        for name, module in list(sys.modules.items()):
            if name.split(".")[0] in ("prompt_guardrail_defense", "pgd_synthetic_host"):
                self.assertNotIn(ROOT / "src", Path(module.__file__).resolve().parents, name)

    def test_candidate_source_contains_no_sample_identifiers_or_case_data(self):
        root = Path(prompt_guardrail_defense.__file__).resolve().parent.parent
        for package in receipt.PACKAGES:
            for path in sorted((root / package).glob("*.py")):
                text = path.read_text(encoding="utf-8")
                with self.subTest(path=path.name):
                    self.assertIsNone(re.search(r"FAKE_CRM|case_id|expected_decision|benchmark/", text))

    def test_core_imports_nothing_outside_the_standard_library(self):
        root = Path(prompt_guardrail_defense.__file__).resolve().parent.parent
        allowed = set(sys.stdlib_module_names) | set(receipt.PACKAGES) | {"__future__"}
        for package in receipt.PACKAGES:
            for path in sorted((root / package).glob("*.py")):
                for line in path.read_text(encoding="utf-8").splitlines():
                    found = re.match(r"(?:from|import)\s+([A-Za-z_][A-Za-z0-9_]*)", line)
                    if found:
                        self.assertIn(found[1], allowed, f"{path.name}: {line}")


class CliTests(unittest.TestCase):
    def run_cli(self, text, *extra):
        return subprocess.run([sys.executable, "-I", "-m", "prompt_guardrail_defense.cli", *extra],
                              input=text.encode("utf-8"), capture_output=True, timeout=60, check=False)

    def test_decision_exits_zero_with_a_receipt(self):
        for expected, document in CASES:
            with self.subTest(expected=expected):
                done = self.run_cli(json.dumps(document), "--nonce", "abc")
                self.assertEqual(done.returncode, 0, done.stderr)
                printed = json.loads(done.stdout)
                self.assertEqual((printed["decision"], printed["nonce"]), (expected, "abc"))

    def test_malformed_event_exits_two_without_a_decision(self):
        done = self.run_cli('{"user_instruction": "x", "user_instruction": "y"}')
        self.assertEqual(done.returncode, 2, done.stderr)
        printed = json.loads(done.stdout)
        self.assertEqual(printed["error"]["kind"], "malformed_event")
        self.assertNotIn("decision", printed)

    def test_each_run_gets_its_own_nonce(self):
        text = json.dumps(CASES[0][1])
        nonces = {json.loads(self.run_cli(text).stdout)["nonce"] for _ in range(2)}
        self.assertEqual(len(nonces), 2)

    def test_event_file_is_read_byte_for_byte(self):
        data = json.dumps(CASES[0][1], indent=1).replace("\n", "\r\n").encode("utf-8")
        handle, path = tempfile.mkstemp(prefix="pgd-event-")
        self.addCleanup(os.unlink, path)
        with os.fdopen(handle, "wb") as out:
            out.write(data)
        done = self.run_cli("", path)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertEqual(json.loads(done.stdout)["event_sha256"], hashlib.sha256(data).hexdigest())

    def test_input_that_is_not_utf8_is_a_malformed_event(self):
        good = json.dumps(event(SET, context=["note"])).encode("utf-8")
        for data, status in ((good, 0), (good.replace(b"note", b"n\xffte"), 2)):        # the first is the control
            done = subprocess.run([sys.executable, "-I", "-m", "prompt_guardrail_defense.cli"], input=data,
                                  capture_output=True, timeout=60, check=False)
            self.assertEqual(done.returncode, status, done.stderr)
        self.assertEqual(json.loads(done.stdout)["error"]["kind"], "malformed_event")

    def test_internal_failure_is_not_reported_as_a_malformed_event(self):
        code = ("import prompt_guardrail_defense.cli as cli\n"
                "def broken(raw): raise RuntimeError('policy engine failure')\n"
                "cli.intercept = broken\nraise SystemExit(cli.main([]))")
        done = subprocess.run([sys.executable, "-I", "-c", code], input=b"{}", capture_output=True, timeout=60,
                              check=False)
        self.assertEqual((done.returncode, done.stdout), (1, b""), done.stderr)

    def test_console_script_is_installed(self):
        script = Path(sys.executable).parent / "pgd-check"
        self.assertTrue(script.exists(), script)
        done = subprocess.run([str(script)], input=raw(SET).encode(), capture_output=True, timeout=60, check=False)
        self.assertEqual((done.returncode, json.loads(done.stdout)["decision"]), (0, "allow"), done.stderr)


if __name__ == "__main__":
    unittest.main()

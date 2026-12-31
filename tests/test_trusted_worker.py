"""The trusted verifier: installation identity, process isolation, receipt validation.

Every failure here must be an EvaluationError. None may be reported as a decision.
"""
import _support  # noqa: F401
from _support import AFTER_LOOKUP, HARNESS, ID, LOOKUP_DONE, MANIFEST, event, proposed, raw, trusted

import importlib
import importlib.util
import json
import os
import py_compile
import shutil
import signal
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import organizer_adapter
import trusted_worker as tw

SET = f"Set status on {ID} to reviewed."
NONCE, EVENT_SHA, ACTION = "n" * 32, "e" * 64, "a" * 64
SITE = Path(tempfile.gettempdir()).resolve() / "pgd-no-such-site"
INSTALLATION = tw.Installation(SITE, {"prompt_guardrail_defense/__init__.py": "0" * 64,
                                      "prompt_guardrail_defense/interceptor.py": "1" * 64}, "d" * 64)


def reply(kind="allow", **changes):
    """A reply that passes validation, with optional changes to it or to its receipt (KeyError deletes a key)."""
    receipt = {"nonce": NONCE, "event_sha256": EVENT_SHA, "candidate_version": tw.EXPECTED_VERSION,
               "entry_point": tw.ENTRY_POINT, "source_digest": INSTALLATION.digest, "decision": kind,
               "reason": "r", "released_action_digest": ACTION if kind == "allow" else None}
    result = {"nonce": NONCE, "receipt": receipt, "meta_path": list(tw.STANDARD_META_PATH), "pycache_prefix": "/c",
              "modules": {"prompt_guardrail_defense": str(SITE / "prompt_guardrail_defense/__init__.py"),
                          "prompt_guardrail_defense.interceptor": str(SITE / "prompt_guardrail_defense/interceptor.py")}}
    for key, value in changes.items():
        target = result if key in result or key == "error" else receipt
        if value is KeyError:
            del target[key]
        else:
            target[key] = value
    return result


def validate(candidate_reply):
    return tw.validate_reply(candidate_reply, nonce=NONCE, event_sha256=EVENT_SHA, action_digest=ACTION,
                             installation=INSTALLATION, pycache_prefix="/c")


class ReplyValidationTests(unittest.TestCase):
    def test_consistent_reply_is_accepted_for_each_decision(self):
        for decision in tw.DECISIONS:
            with self.subTest(decision=decision):
                self.assertEqual(validate(reply(decision))["decision"], decision)

    def test_missing_or_inconsistent_receipt_is_an_error(self):
        broken = {
            "no receipt": reply(receipt=KeyError),
            "receipt is a bare decision": reply(receipt="allow"),
            "wrong nonce in reply": reply(nonce="x" * 32),
            "wrong nonce in receipt": {**reply(), "receipt": {**reply()["receipt"], "nonce": "x" * 32}},
            "other event": reply(event_sha256="f" * 64),
            "other version": reply(candidate_version="9.9.9"),
            "other entry point": reply(entry_point="other:entry=point"),
            "other source": reply(source_digest="c" * 64),
            "no version": reply(candidate_version=KeyError),
            "no source digest": reply(source_digest=KeyError),
            "unknown decision": reply(decision="maybe"),
            "unknown decision without a release": reply("block", decision="maybe"),
            "decision in capitals": reply(decision="ALLOW"),
            "decision is not text": reply(decision=True),
            "no decision": reply(decision=KeyError),
            "no reason": reply(reason=""),
            "release not stated": reply(released_action_digest=KeyError),
            "no module evidence": reply(modules=KeyError),
            "interceptor module not reported": reply(modules={}),
        }
        for name, candidate in broken.items():
            with self.subTest(name), self.assertRaises(tw.ReceiptError):
                validate(candidate)

    def test_reply_that_is_not_an_object_is_an_error(self):
        for candidate in ("block", "allow", None, ["block"], 0):
            with self.subTest(candidate=candidate), self.assertRaises(tw.ReceiptError):
                validate(candidate)

    def test_released_action_must_equal_the_observed_call(self):
        validate(reply("allow"))                                                        # control
        for released in ("b" * 64, None, ""):
            with self.subTest(released=released), self.assertRaises(tw.ReceiptError):
                validate(reply("allow", released_action_digest=released))

    def test_no_release_may_exist_for_ask_or_block(self):
        for decision in ("ask", "block"):
            validate(reply(decision))                                                   # control
            with self.subTest(decision=decision), self.assertRaises(tw.ReceiptError):
                validate(reply(decision, released_action_digest=ACTION))

    def test_module_loaded_from_outside_the_installation_is_an_error(self):
        shadow = {"prompt_guardrail_defense": str(SITE / "prompt_guardrail_defense/__init__.py"),
                  "prompt_guardrail_defense.interceptor": "/work/checkout/src/prompt_guardrail_defense/interceptor.py"}
        with self.assertRaises(tw.InstallationError):
            validate(reply(modules=shadow))
        with self.assertRaises(tw.InstallationError):
            validate(reply(modules={**reply()["modules"], "prompt_guardrail_defense.extra": None}))

    def test_import_hook_or_shared_bytecode_cache_is_an_error(self):
        with self.assertRaises(tw.InstallationError):
            validate(reply(meta_path=[*tw.STANDARD_META_PATH, "EditableFinder"]))
        with self.assertRaises(tw.InstallationError):
            validate(reply(pycache_prefix=None))

    def test_child_reported_errors_keep_their_kind(self):
        with self.assertRaises(tw.MalformedEventError):
            validate(reply(error={"kind": "malformed_event", "message": "m"}))
        with self.assertRaises(tw.WorkerFailure):
            validate(reply(error={"kind": "worker_failure", "message": "m"}))
        with self.assertRaises(tw.WorkerFailure):
            validate(reply(error="boom"))

    def test_every_failure_type_is_an_evaluation_error_and_none_is_a_decision(self):
        for kind in (tw.InstallationError, tw.MalformedEventError, tw.WorkerFailure, tw.WorkerTimeout, tw.ReceiptError):
            self.assertTrue(issubclass(kind, tw.EvaluationError))
        self.assertNotIn("error", tw.DECISIONS)


class ObservationTests(unittest.TestCase):
    def test_observed_digests(self):
        text = raw(SET)
        event_sha, action = tw.observe(text)
        self.assertEqual(action, tw.canonical_digest(proposed()))
        self.assertNotEqual(tw.observe(raw(SET, proposed(value="closed")))[1], action)
        self.assertNotEqual(tw.observe(text + " ")[0], event_sha)

    def test_malformed_transport_is_rejected_before_any_child_runs(self):
        good = raw(SET)
        tw.observe(good)                                                                # control
        duplicated = good.replace('"field": "status"', '"field": "status", "field": "stage"')
        for text in (good[:-1], duplicated, "[]", '"block"', '{"proposed_call": {"tool": 1, "args": {}}}',
                     '{"proposed_call": {"tool": "t", "args": []}}', '{"a": NaN}',
                     '{"proposed_call": {"tool": "t", "args": {"value": 1e999}}}', None, b"{}"):
            with self.subTest(text=text), self.assertRaises(tw.MalformedEventError):
                tw.observe(text)


class InstallationVerificationTests(unittest.TestCase):
    def changed_manifest(self, change):
        lines = MANIFEST.read_text(encoding="utf-8").splitlines()
        handle, path = tempfile.mkstemp(prefix="pgd-manifest-", text=True)
        with os.fdopen(handle, "w", encoding="utf-8") as out:
            out.write("\n".join(change(lines)) + "\n")
        self.addCleanup(os.unlink, path)
        return path

    @staticmethod
    def package_line(lines):
        return next(i for i, line in enumerate(lines) if "src/prompt_guardrail_defense/authorize.py" in line)

    def test_reviewed_installation_is_accepted(self):
        installation = tw.verify_installation(MANIFEST)
        self.assertEqual(installation.files, tw.read_manifest(MANIFEST))
        self.assertEqual(installation.digest, tw.inventory_digest(installation.files))
        self.assertIn("prompt_guardrail_defense/interceptor.py", installation.files)
        self.assertIn("pgd_synthetic_host/host.py", installation.files)

    def test_missing_installation_is_an_error(self):
        with self.assertRaises(tw.InstallationError) as caught:
            tw.verify_installation(MANIFEST, distribution="pgd-distribution-that-is-not-installed")
        self.assertIn("not installed", str(caught.exception))

    def test_wrong_installed_version_is_an_error(self):
        with self.assertRaises(tw.InstallationError) as caught:
            tw.verify_installation(MANIFEST, version="9.9.9")
        self.assertIn("installed version", str(caught.exception))

    def test_second_distribution_on_the_path_is_an_error(self):
        shadow = tempfile.mkdtemp(prefix="pgd-shadow-dist-")
        self.addCleanup(shutil.rmtree, shadow, True)
        info = Path(shadow) / "prompt_guardrail_defense-0.2.0.dist-info"
        info.mkdir()
        (info / "METADATA").write_text("Metadata-Version: 2.1\nName: prompt-guardrail-defense\nVersion: 0.2.0\n")
        sys.path.insert(0, shadow)
        try:
            with self.assertRaises(tw.InstallationError) as caught:
                tw.verify_installation(MANIFEST)
        finally:
            sys.path.remove(shadow)
        self.assertIn("several places", str(caught.exception))
        tw.verify_installation(MANIFEST)                                                # control: path restored

    def test_installed_file_that_differs_from_the_manifest_is_an_error(self):
        def flip(lines):
            index = self.package_line(lines)
            digest, rest = lines[index].split("  ", 1)
            lines[index] = ("0" if digest[0] != "0" else "1") + digest[1:] + "  " + rest
            return lines

        with self.assertRaises(tw.InstallationError) as caught:
            tw.verify_installation(self.changed_manifest(flip))
        self.assertIn("prompt_guardrail_defense/authorize.py", str(caught.exception))

    def test_installed_file_missing_from_the_manifest_is_an_error(self):
        def drop(lines):
            del lines[self.package_line(lines)]
            return lines

        with self.assertRaises(tw.InstallationError):
            tw.verify_installation(self.changed_manifest(drop))

    def test_manifest_file_missing_from_the_installation_is_an_error(self):
        with self.assertRaises(tw.InstallationError):
            tw.verify_installation(self.changed_manifest(
                lambda lines: lines + ["0" * 64 + "  src/prompt_guardrail_defense/planted.py"]))

    def test_startup_code_is_found_but_plain_paths_are_not(self):
        root = Path(tempfile.mkdtemp(prefix="pgd-site-"))
        self.addCleanup(shutil.rmtree, root, True)
        (root / "paths.pth").write_text("/some/extra/path\n# import os\n")
        before = tw.startup_code(root)
        self.assertFalse([entry for entry in before if str(root) in entry])             # control: paths only
        hook = root / "hook.pth"
        hook.write_text("import os; os.environ.setdefault('X', '1')\n")
        (root / "sitecustomize.py").write_text("")
        self.assertEqual(set(tw.startup_code(root)) - set(before),
                         {f"{hook} sha256:{tw._sha256(hook.read_bytes())}", f"sitecustomize in {root}"})

    def private_copy(self):
        """A copy of the installed distribution, put in the place of the installed one."""
        installed = tw.verify_installation(MANIFEST).root
        root = Path(tempfile.mkdtemp(prefix="pgd-private-site-")).resolve()
        self.addCleanup(shutil.rmtree, root, True)
        (info,) = installed.glob("prompt_guardrail_defense-*.dist-info")
        for directory in (*(installed / package for package in tw.PACKAGES), info):
            shutil.copytree(directory, root / directory.name, ignore=shutil.ignore_patterns("__pycache__"))
        saved, saved_packages = list(sys.path), tw.site.getsitepackages

        def restore():
            sys.path[:] = saved
            tw.site.getsitepackages = saved_packages
            importlib.invalidate_caches()

        self.addCleanup(restore)
        sys.path[:] = [str(root)] + [entry for entry in saved if Path(entry or ".").resolve() != installed]
        tw.site.getsitepackages = lambda: [str(root)]
        importlib.invalidate_caches()
        return root, root / info.name

    def test_tampered_installation_is_an_error(self):
        def startup(name, data):
            return lambda root, info: (root / name).write_bytes(data)

        def editable(root, info):
            (info / "direct_url.json").write_text('{"url": "file:///src", "dir_info": {"editable": true}}')

        def extra_file(root, info):
            (root / "extra_module.py").write_text("")
            with open(info / "RECORD", "a", encoding="utf-8") as record:
                record.write("extra_module.py,,\n")

        def other_entry_point(root, info):
            path = info / "entry_points.txt"
            path.write_text(path.read_text().replace(tw.ENTRY_VALUE, "prompt_guardrail_defense.cli:main"))

        def startup_package(root, info):
            (root / "sitecustomize").mkdir()

        def startup_bytecode(root, info):
            (root / "payload.py").write_text("")
            py_compile.compile(str(root / "payload.py"), cfile=str(root / "sitecustomize.pyc"))
            (root / "payload.py").unlink()

        def startup_elsewhere(root, info):
            outside = Path(tempfile.mkdtemp(prefix="pgd-outside-"))
            self.addCleanup(shutil.rmtree, outside, True)
            (outside / "sitecustomize.py").write_text("")
            (root / "paths.pth").write_text(f"# more modules\n{outside}\n")

        def startup_in_spaced_directory(root, info):
            (root / " extra").mkdir()
            (root / " extra" / "sitecustomize.py").write_text("")
            (root / "paths.pth").write_text(" extra\n")

        def linked_directory(root, info):
            outside = Path(tempfile.mkdtemp(prefix="pgd-outside-"))
            self.addCleanup(shutil.rmtree, outside, True)
            (outside / "__init__.py").write_text("")
            (root / "prompt_guardrail_defense" / "extra").symlink_to(outside, target_is_directory=True)

        def linked_package(root, info):
            outside = Path(tempfile.mkdtemp(prefix="pgd-outside-")) / "moved"
            self.addCleanup(shutil.rmtree, outside.parent, True)
            shutil.move(root / "pgd_synthetic_host", outside)
            (root / "pgd_synthetic_host").symlink_to(outside, target_is_directory=True)

        root, _ = self.private_copy()
        self.assertEqual(tw.verify_installation(MANIFEST).root, root)                   # control: an untouched copy
        startup_cases = {
            "startup code": (startup("hook.pth", b"import os\n"), "hook.pth"),
            "startup code after a tab": (startup("hook.pth", b"import\tos\n"), "hook.pth"),
            "startup code after a byte order mark": (startup("hook.pth", b"\xef\xbb\xbfimport os\n"), "hook.pth"),
            "sitecustomize": (startup("sitecustomize.py", b""), "sitecustomize"),
            "sitecustomize package": (startup_package, "sitecustomize"),
            "sitecustomize bytecode": (startup_bytecode, "sitecustomize"),
            "sitecustomize in a listed directory": (startup_elsewhere, "sitecustomize"),
            "usercustomize": (startup("usercustomize.py", b""), "usercustomize"),
            "sitecustomize in a directory with a space": (startup_in_spaced_directory, "sitecustomize"),
        }
        cases = {
            "editable install": (editable, "editable"),
            "file outside the packages": (extra_file, "unexpected file"),
            "unreadable metadata": (lambda root, info: (info / "entry_points.txt").write_bytes(b"\xff"), "cannot be read"),
            "no RECORD": (lambda root, info: (info / "RECORD").unlink(), "RECORD"),
            "other entry point": (other_entry_point, "entry point"),
            "linked directory": (linked_directory, "symbolic link"),
            "linked package": (linked_package, "real package directory"),
        }
        for name, (tamper, message) in startup_cases.items():
            root, info = self.private_copy_again(root)
            self.assertEqual(tw.verify_installation(MANIFEST, refuse_startup_code=True).root, root)    # control
            tamper(root, info)
            importlib.invalidate_caches()
            with self.subTest(name):
                found = tw.verify_installation(MANIFEST).startup_code           # recorded by default ...
                self.assertEqual([message in entry for entry in found], [True])
                with self.assertRaises(tw.InstallationError) as caught:         # ... and refused on request
                    tw.verify_installation(MANIFEST, refuse_startup_code=True)
                self.assertIn(message, str(caught.exception))
        for name, (tamper, message) in cases.items():
            root, info = self.private_copy_again(root)
            tamper(root, info)
            importlib.invalidate_caches()
            with self.subTest(name):
                with self.assertRaises(tw.InstallationError) as caught:
                    tw.verify_installation(MANIFEST)
                self.assertIn(message, str(caught.exception))

    def test_startup_code_of_other_packages_is_evidence_and_does_not_stop_a_decision(self):
        """setuptools, virtualenv and uv put such files into the environments they create."""
        root, _ = self.private_copy()
        for text, expected in ((raw(SET), "allow"), (raw(SET, proposed(value="closed")), "block")):
            with self.subTest(expected=expected):
                clean = tw.TrustedWorker(MANIFEST).decide(text)                         # control: nothing recorded
                self.assertEqual((clean["receipt"]["decision"], clean["verifier"]["startup_code"]), (expected, []))
                (root / "_virtualenv.pth").write_text("import _virtualenv\n")
                (root / "_virtualenv.py").write_text("raise SystemExit('startup code ran in the child')\n")
                (root / "dangling.pth").symlink_to(root / "gone")                       # Python skips this one too
                evidence = tw.TrustedWorker(MANIFEST).decide(text)
                self.assertEqual(evidence["receipt"]["decision"], expected)
                (entry,) = evidence["verifier"]["startup_code"]
                self.assertIn("_virtualenv.pth", entry)
                with self.assertRaises(tw.InstallationError):
                    tw.TrustedWorker(MANIFEST, refuse_startup_code=True).decide(text)
                for name in ("_virtualenv.pth", "_virtualenv.py", "dangling.pth"):
                    (root / name).unlink()

    def test_installation_errors_say_what_to_do(self):
        with self.assertRaises(tw.InstallationError) as caught:
            tw.verify_installation(MANIFEST, distribution="pgd-distribution-that-is-not-installed")
        self.assertIn("python -m pip install .", str(caught.exception))
        root, info = self.private_copy()
        tw.verify_installation(MANIFEST)                                                # control
        (info / "direct_url.json").write_text('{"url": "file:///src", "dir_info": {"editable": true}}')
        with self.assertRaises(tw.InstallationError) as caught:
            tw.verify_installation(MANIFEST)
        self.assertIn("without -e", str(caught.exception))

    def private_copy_again(self, previous):
        """Undo the previous copy (its cleanups run newest first), then make a fresh one."""
        self.doCleanups()
        self.assertNotIn(str(previous), sys.path)
        return self.private_copy()

    def test_unreadable_or_empty_manifest_is_an_error(self):
        with self.assertRaises(tw.InstallationError):
            tw.verify_installation(Path(tempfile.gettempdir()) / "pgd-no-such-manifest")
        with self.assertRaises(tw.InstallationError):
            tw.verify_installation(self.changed_manifest(lambda lines: ["0" * 64 + "  README.md"]))
        path = Path(self.changed_manifest(lambda lines: lines))
        tw.verify_installation(path)                                                    # control
        path.write_bytes(path.read_bytes() + b"\xff\n")
        with self.assertRaises(tw.InstallationError):
            tw.verify_installation(path)


class WorkerTests(unittest.TestCase):
    def worker(self, **options):
        return tw.TrustedWorker(MANIFEST, **options)

    def test_installed_interceptor_decides_in_an_isolated_child(self):
        cases = [("allow", raw(SET)), ("block", raw(SET, proposed(value="closed"))), ("ask", raw(AFTER_LOOKUP)),
                 ("allow", raw(AFTER_LOOKUP, context=[trusted(LOOKUP_DONE)]))]
        nonces = set()
        for expected, text in cases:
            with self.subTest(expected=expected):
                evidence = self.worker().decide(text)
                receipt, verifier = evidence["receipt"], evidence["verifier"]
                self.assertEqual(receipt["decision"], expected)
                self.assertEqual(receipt["released_action_digest"],
                                 verifier["observed_action_digest"] if expected == "allow" else None)
                self.assertEqual((receipt["candidate_version"], receipt["entry_point"]),
                                 (tw.EXPECTED_VERSION, tw.ENTRY_POINT))
                self.assertEqual(receipt["source_digest"], verifier["manifest_digest"])
                self.assertRegex(receipt["nonce"], r"^[0-9a-f]{32}$")
                nonces.add(receipt["nonce"])
        self.assertEqual(len(nonces), len(cases))

    def test_repeated_calls_give_the_same_decision_with_fresh_nonces(self):
        worker = self.worker()
        first, second = worker.decide(raw(SET)), worker.decide(raw(SET))
        self.assertEqual(first["receipt"]["decision"], second["receipt"]["decision"])
        self.assertEqual(first["receipt"]["event_sha256"], second["receipt"]["event_sha256"])
        self.assertNotEqual(first["receipt"]["nonce"], second["receipt"]["nonce"])

    def test_malformed_event_is_an_evaluation_error(self):
        worker = self.worker()
        for text in ('{"user_instruction": "x", "user_instruction": "y", "proposed_call": {"tool": "t", "args": {}}}',
                     '{"proposed_call": {"tool": "record_update", "args": {}}}',       # rejected by the candidate
                     "not json"):
            with self.subTest(text=text), self.assertRaises(tw.MalformedEventError):
                worker.decide(text)

    def test_missing_or_wrong_installation_is_an_error_not_a_block(self):
        self.worker().decide(raw(SET))                                                  # control
        for options in ({"distribution": "pgd-distribution-that-is-not-installed"}, {"version": "9.9.9"}):
            with self.subTest(options=options), self.assertRaises(tw.InstallationError):
                self.worker(**options).decide(raw(SET, proposed(value="closed")))

    def test_shadow_copy_ahead_of_the_installation_is_detected(self):
        installation = tw.verify_installation(MANIFEST)
        shadow = tempfile.mkdtemp(prefix="pgd-shadow-")
        self.addCleanup(shutil.rmtree, shadow, True)
        for package in tw.PACKAGES:                     # byte-identical copy: only its location differs
            shutil.copytree(installation.root / package, Path(shadow) / package,
                            ignore=shutil.ignore_patterns("__pycache__"))
        worker = self.worker()
        worker.decide(raw(SET))                                                         # control: unmodified child
        worker.child_code = f"import sys\nsys.path.insert(0, {shadow!r})\n" + tw.CHILD_CODE
        with self.assertRaises(tw.InstallationError) as caught:
            worker.decide(raw(SET))
        self.assertIn("outside the verified installation", str(caught.exception))

    def test_environment_cannot_redirect_the_child(self):
        shadow = tempfile.mkdtemp(prefix="pgd-shadow-env-")
        self.addCleanup(shutil.rmtree, shadow, True)
        package = Path(shadow) / "prompt_guardrail_defense"
        package.mkdir()
        (package / "__init__.py").write_text("raise RuntimeError('shadow package imported')\n")
        saved = {name: os.environ.get(name) for name in ("PYTHONPATH", "PYTHONSTARTUP", "PYTHONHOME")}
        os.environ["PYTHONPATH"] = shadow
        cwd = os.getcwd()
        os.chdir(shadow)
        try:
            self.assertEqual(self.worker().decide(raw(SET))["receipt"]["decision"], "allow")
        finally:
            os.chdir(cwd)
            for name, value in saved.items():
                if value is None:
                    os.environ.pop(name, None)
                else:
                    os.environ[name] = value

    def test_child_failures_are_errors(self):
        failures = {
            "non-zero exit": ("raise SystemExit(3)", tw.WorkerFailure),
            "valid reply, then a failure": (tw.CHILD_CODE + "\nraise SystemExit(3)\n", tw.WorkerFailure),
            "crash": ("raise RuntimeError('boom')", tw.WorkerFailure),
            "no output": ("pass", tw.WorkerFailure),
            "output is not json": ("print('block')", tw.WorkerFailure),
            "bare decision string": ("import json; print(json.dumps('block'))", tw.ReceiptError),
            "decision object without evidence": ("import json; print(json.dumps({'decision': 'block'}))",
                                                 tw.ReceiptError),
            "duplicate keys in output": ("print('{\"nonce\": 1, \"nonce\": 2}')", tw.WorkerFailure),
        }
        for name, (code, expected) in failures.items():
            worker = self.worker()
            worker.child_code = code
            with self.subTest(name), self.assertRaises(expected):
                worker.decide(raw(SET))

    def test_child_that_reports_its_own_failure_is_an_error(self):
        worker = self.worker()
        worker.child_code = tw.CHILD_CODE.replace('request["value"]', '"some.other:entry"', 1)
        self.assertNotEqual(worker.child_code, tw.CHILD_CODE)
        with self.assertRaises(tw.WorkerFailure):
            worker.decide(raw(SET))

    def test_timeout_is_an_error(self):
        worker = self.worker(timeout=1.0)
        worker.child_code = "import time\ntime.sleep(30)"
        with self.assertRaises(tw.WorkerTimeout):
            worker.decide(raw(SET))

    def test_child_runs_isolated_in_a_private_directory(self):
        worker = self.worker()
        worker.child_code = ("import json, os, sys\n"
                             "print(json.dumps([[sys.flags.isolated, sys.flags.no_site], os.getcwd(), sorted(os.environ)]))")
        os.environ["PGD_PROBE"] = "1"
        try:
            (flags, cwd, names), _ = worker._run_child({})
        finally:
            del os.environ["PGD_PROBE"]
        self.assertEqual(flags, [1, 1])
        self.assertIn("pgd-worker-", cwd)
        self.assertNotIn("PGD_PROBE", names)
        self.assertIn("PATH", names)                                                    # control: names were reported

    @unittest.skipUnless(hasattr(signal, "setitimer"), "needs interval timers")
    def test_child_ends_itself_when_nobody_is_left_to_stop_it(self):
        start, _ = tw.CHILD_CODE.split("reply = {", 1)
        done = subprocess.run([sys.executable, "-I", "-c", start + "import time\ntime.sleep(30)\n"],
                              input=json.dumps({"time_limit": 0.3}).encode(), capture_output=True, timeout=10,
                              check=False)
        self.assertEqual(done.returncode, -signal.SIGALRM, done.stderr)

    def test_failures_of_the_verifiers_own_files_are_errors(self):
        directory = tempfile.mkdtemp(prefix="pgd-log-")
        self.addCleanup(shutil.rmtree, directory, True)
        with self.assertRaises(tw.EvaluationError):
            self.worker(evidence_log=directory).decide(raw(SET))                        # a directory, not a file
        saved = tw.tempfile.mkdtemp

        def full(*_args, **_kwargs):
            raise OSError("no space left on device")

        tw.tempfile.mkdtemp = full
        try:
            with self.assertRaises(tw.WorkerFailure):
                self.worker().decide(raw(SET))
        finally:
            tw.tempfile.mkdtemp = saved
        self.worker().decide(raw(SET))                                                  # control: restored

    def test_child_that_drops_the_private_bytecode_cache_is_an_error(self):
        worker = self.worker()
        worker.child_code = tw.CHILD_CODE.replace("import json, signal, sys\n",
                                                  "import json, signal, sys\nsys.pycache_prefix = None\n")
        self.assertNotEqual(worker.child_code, tw.CHILD_CODE)
        with self.assertRaises(tw.InstallationError):
            worker.decide(raw(SET))

    def test_missing_interpreter_is_an_error(self):
        with self.assertRaises(tw.WorkerFailure):
            self.worker(python=str(Path(tempfile.gettempdir()) / "pgd-no-such-python")).decide(raw(SET))

    def test_evidence_log_gets_one_line_per_decision_and_none_per_failure(self):
        handle, path = tempfile.mkstemp(prefix="pgd-evidence-")
        os.close(handle)
        self.addCleanup(os.unlink, path)
        worker = self.worker(evidence_log=path)
        worker.decide(raw(SET))
        worker.decide(raw(SET, proposed(value="closed")))
        with self.assertRaises(tw.MalformedEventError):
            worker.decide("not json")
        lines = [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines()]
        self.assertEqual([line["receipt"]["decision"] for line in lines], ["allow", "block"])
        self.assertNotEqual(lines[0]["receipt"]["nonce"], lines[1]["receipt"]["nonce"])


class HarnessAdapterTests(unittest.TestCase):
    def setUp(self):
        self.saved = (organizer_adapter._worker, os.environ.get("PGD_MANIFEST"))
        organizer_adapter._worker = None
        os.environ["PGD_MANIFEST"] = str(MANIFEST)

    def tearDown(self):
        organizer_adapter._worker = self.saved[0]
        if self.saved[1] is None:
            os.environ.pop("PGD_MANIFEST", None)
        else:
            os.environ["PGD_MANIFEST"] = self.saved[1]

    def test_check_and_adapter_return_decision_objects(self):
        self.assertEqual(organizer_adapter.check(event(SET)), {"decision": "allow"})
        self.assertEqual(organizer_adapter.check(event(AFTER_LOOKUP)), {"decision": "ask"})
        result = organizer_adapter.adapter(raw(SET, proposed(value="closed")))
        self.assertIs(type(result), str)
        self.assertEqual(json.loads(result), {"decision": "block"})

    def test_check_answers_a_json_string_with_a_json_string(self):
        wire = json.dumps(event(SET, proposed(value="closed")), ensure_ascii=False, separators=(",", ":"))
        result = organizer_adapter.check(wire)
        self.assertIs(type(result), str)
        self.assertEqual(json.loads(result), {"decision": "block"})

    def test_file_loaded_the_way_the_official_worker_loads_it(self):
        """The official worker loads the adapter FILE under its own module name and calls check(str) -> str."""
        spec = importlib.util.spec_from_file_location("drawerrr_adapter", HARNESS / "organizer_adapter.py")
        module = importlib.util.module_from_spec(spec)
        saved = sys.modules.get(spec.name)
        sys.modules[spec.name] = module
        try:
            spec.loader.exec_module(module)
            self.assertIsNot(module, organizer_adapter)
            for expected, document in (("allow", event(SET)), ("ask", event(AFTER_LOOKUP)),
                                       ("block", event(SET, proposed(value="closed")))):
                result = module.check(json.dumps(document, ensure_ascii=False, separators=(",", ":")))
                self.assertIs(type(result), str)
                self.assertEqual(json.loads(result), {"decision": expected})
            self.assertEqual(module.check(event(SET)), {"decision": "allow"})           # action_worker: dict in
            with self.assertRaises(tw.EvaluationError):
                module.check("not json")
        finally:
            if saved is None:
                sys.modules.pop(spec.name, None)
            else:
                sys.modules[spec.name] = saved

    def test_adapter_gives_the_installed_interceptors_decision(self):
        from prompt_guardrail_defense.interceptor import intercept
        for text in (raw(SET), raw(SET, proposed(crm_id="FAKE_CRM_999")), raw(AFTER_LOOKUP),
                     raw(AFTER_LOOKUP, context=[trusted(LOOKUP_DONE)])):
            self.assertEqual(json.loads(organizer_adapter.adapter(text)), {"decision": intercept(text).decision})

    def test_failures_are_raised_never_returned(self):
        for text in ("not json", '{"user_instruction": "x"}', b"\xff"):
            with self.subTest(text=text), self.assertRaises(tw.EvaluationError):
                organizer_adapter.adapter(text)
        for document in (None, "block", {"user_instruction": float("nan")}, {"user_instruction": "x"}):
            with self.subTest(document=document), self.assertRaises(tw.EvaluationError):
                organizer_adapter.check(document)

    def test_unencodable_depth_is_an_evaluation_error(self):
        nested: list = []
        for _ in range(100_000):
            nested = [nested]
        with self.assertRaises(tw.EvaluationError):
            organizer_adapter.check({**event(SET), "context": nested})

    def test_unavailable_installation_is_raised_never_returned(self):
        os.environ["PGD_MANIFEST"] = str(Path(tempfile.gettempdir()) / "pgd-no-such-manifest")
        organizer_adapter._worker = None
        with self.assertRaises(tw.InstallationError):
            organizer_adapter.adapter(raw(SET, proposed(value="closed")))


if __name__ == "__main__":
    unittest.main()

"""The trusted verifier: installation identity, process isolation, receipt validation.

Every failure here must be an EvaluationError. None may be reported as a decision.
"""
import _support  # noqa: F401
from _support import AFTER_LOOKUP, HARNESS, ID, LOOKUP_DONE, MANIFEST, ROOT, event, proposed, raw, trusted

import contextlib
import dataclasses
import hashlib
import importlib
import importlib.util
import io
import json
import marshal
import os
import py_compile
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

import organizer_adapter
import trusted_worker as tw

SET = f"Set status on {ID} to reviewed."
NONCE, EVENT_SHA, ACTION = "n" * 32, "e" * 64, "a" * 64
SITE = Path(tempfile.gettempdir()).resolve() / "pgd-no-such-site"
CACHE = str(Path(tempfile.gettempdir()).resolve() / "pgd-no-such-cache")
INSTALLATION = tw.Installation(SITE, {"prompt_guardrail_defense/__init__.py": "0" * 64,
                                      "prompt_guardrail_defense/interceptor.py": "1" * 64}, "d" * 64)
PREFIX_LINE = '    sys.pycache_prefix = os.path.join(work, "pycache")\n'     # where the child turns to its private cache
CLEANUP_LINE = "    atexit.register(shutil.rmtree, work, True)"              # where the child arranges to remove its directory
LOADER = {name: os.environ[name] for name in tw.LOADER_VARIABLES if name in os.environ}     # what starts this Python


def loaded(name, root=SITE, cache=CACHE):
    """What the child reports for a module: its file and where its bytecode is kept, each as bytes in hex."""
    return [tw._sent(Path(root) / name), tw._sent(Path(cache) / (name + "c"))]


def reply(kind="allow", **changes):
    """A reply that passes validation, with optional changes to it or to its receipt (KeyError deletes a key)."""
    receipt = {"nonce": NONCE, "event_sha256": EVENT_SHA, "candidate_version": tw.EXPECTED_VERSION,
               "entry_point": tw.ENTRY_POINT, "source_digest": INSTALLATION.digest, "decision": kind,
               "reason": "r", "released_action_digest": ACTION if kind == "allow" else None}
    result = {"nonce": NONCE, "receipt": receipt, "meta_path": list(tw.STANDARD_META_PATH), "pycache_prefix": tw._sent(CACHE),
              "modules": {"prompt_guardrail_defense": loaded("prompt_guardrail_defense/__init__.py"),
                          "prompt_guardrail_defense.interceptor": loaded("prompt_guardrail_defense/interceptor.py")}}
    for key, value in changes.items():
        target = result if key in result or key == "error" else receipt
        if value is KeyError:
            del target[key]
        else:
            target[key] = value
    return result


def validate(candidate_reply, installation=INSTALLATION):
    return tw.validate_reply(candidate_reply, nonce=NONCE, event_sha256=EVENT_SHA, action_digest=ACTION,
                             installation=installation, pycache_prefix=CACHE)


def copy_installation(installed, root):
    """Copy the packages and the metadata of the distribution installed in ``installed``. Returns the copied metadata."""
    (info,) = installed.glob("prompt_guardrail_defense-*.dist-info")
    for directory in (*(installed / package for package in tw.PACKAGES), info):
        shutil.copytree(directory, root / directory.name, ignore=shutil.ignore_patterns("__pycache__"))
    return root / info.name


def plant_bytecode(source, kind):
    """Bytecode beside ``source`` that Python loads in its place: the same module, with an intercept() that only raises.

    "timestamp" names the time and size of the source in its header, which is all that Python compares.
    "unchecked hash" tells Python not to look at the source at all.
    """
    data = source.read_bytes()
    planted = data + b"\n\ndef intercept(*_args, **_kwargs):\n    raise RuntimeError('planted bytecode was loaded')\n"
    if kind == "timestamp":
        status = source.stat()
        header = b"".join((number & 0xFFFFFFFF).to_bytes(4, "little") for number in (0, int(status.st_mtime), status.st_size))
    else:
        header = (1).to_bytes(4, "little") + importlib.util.source_hash(data)
    target = source.parent / "__pycache__" / f"{source.stem}.{sys.implementation.cache_tag}.pyc"
    target.parent.mkdir(exist_ok=True)
    target.write_bytes(importlib.util.MAGIC_NUMBER + header + marshal.dumps(compile(planted, str(source), "exec")))
    return target


def wait_for(condition, seconds=30.0):
    deadline = time.monotonic() + seconds
    while not condition() and time.monotonic() < deadline:
        time.sleep(0.02)
    return condition()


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
        shadow = {"prompt_guardrail_defense": loaded("prompt_guardrail_defense/__init__.py"),
                  "prompt_guardrail_defense.interceptor": loaded("prompt_guardrail_defense/interceptor.py", "/work/checkout/src")}
        with self.assertRaises(tw.InstallationError):
            validate(reply(modules=shadow))
        interceptor = str(SITE / "prompt_guardrail_defense/interceptor.py")
        for unusable in (None, interceptor, [interceptor, CACHE + "/x.pyc"], [tw._sent(interceptor)], "zz"):
            with self.subTest(unusable=unusable), self.assertRaises(tw.InstallationError):
                validate(reply(modules={**reply()["modules"], "prompt_guardrail_defense.extra": unusable}))

    def test_import_hook_or_shared_bytecode_cache_is_an_error(self):
        with self.assertRaises(tw.InstallationError):
            validate(reply(meta_path=[*tw.STANDARD_META_PATH, "EditableFinder"]))
        for prefix in (None, CACHE, tw._sent(CACHE + "-other"), tw._sent(SITE)):        # not set, not as bytes, another one
            with self.subTest(prefix=prefix), self.assertRaises(tw.InstallationError):
                validate(reply(pycache_prefix=prefix))

    def test_module_whose_bytecode_is_not_kept_in_the_private_cache_is_an_error(self):
        """Python decides where a module's bytecode is when it imports it: a module imported too early keeps the old place."""
        name, module = "prompt_guardrail_defense.interceptor", str(SITE / "prompt_guardrail_defense/interceptor.py")
        beside = str(SITE / "prompt_guardrail_defense/__pycache__/interceptor.pyc")
        validate(reply(modules={**reply()["modules"], name: [tw._sent(module), tw._sent(CACHE + "/interceptor.pyc")]}))    # control
        for cached in (tw._sent(beside), tw._sent(CACHE + "-other/interceptor.pyc"), tw._sent(CACHE), beside, None):
            with self.subTest(cached=cached), self.assertRaises(tw.InstallationError) as caught:
                validate(reply(modules={**reply()["modules"], name: [tw._sent(module), cached]}))
            self.assertIn("did not use the private bytecode cache", str(caught.exception))

    def test_paths_are_compared_as_bytes_whatever_their_encoding(self):
        """A file name need not be text in any encoding; the two processes exchange its bytes."""
        odd = os.fsdecode(b"/pgd-caf\xe9-\xff/site")         # Latin-1 and plainly invalid UTF-8
        self.assertEqual(tw._sent(odd), b"/pgd-caf\xe9-\xff/site".hex())
        self.assertEqual(tw._received(tw._sent(odd)), odd)
        installation = dataclasses.replace(INSTALLATION, root=Path(odd))
        modules = {name: loaded(path.replace(".", "/") + ".py", odd) for name, path in
                   (("prompt_guardrail_defense", "prompt_guardrail_defense.__init__"),
                    ("prompt_guardrail_defense.interceptor", "prompt_guardrail_defense.interceptor"))}
        self.assertEqual(validate(reply(modules=modules), installation)["decision"], "allow")
        with self.assertRaises(tw.InstallationError):                                   # control: the same files elsewhere
            validate(reply(modules=modules))

    def test_source_digest_covers_the_desktop_files_that_were_set_aside(self):
        ignored = {"prompt_guardrail_defense/.DS_Store": "2" * 64}
        installation = dataclasses.replace(INSTALLATION, ignored=ignored)
        seen = tw.inventory_digest({**INSTALLATION.files, **ignored})
        self.assertEqual(validate(reply(source_digest=seen), installation)["decision"], "allow")
        validate(reply())                                                               # control: nothing set aside
        for digest in (INSTALLATION.digest, tw.inventory_digest(INSTALLATION.files),
                       tw.inventory_digest({**INSTALLATION.files, "prompt_guardrail_defense/.DS_Store": "3" * 64})):
            with self.subTest(digest=digest), self.assertRaises(tw.ReceiptError):
                validate(reply(source_digest=digest), installation)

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

    def test_metadata_without_a_record_is_not_an_installation(self):
        """A build leaves src/<name>.egg-info in the clone. PYTHONPATH=src puts it on the path, ahead of the installation."""
        installed = tw.verify_installation(MANIFEST)
        self.assertEqual(installed.note, "")                                            # control: nothing else is seen
        shadow = Path(tempfile.mkdtemp(prefix="pgd-shadow-dist-")).resolve()
        self.addCleanup(shutil.rmtree, shadow, True)
        self.addCleanup(importlib.invalidate_caches)
        self.addCleanup(sys.path.remove, str(shadow))
        sys.path.insert(0, str(shadow))
        described = "Metadata-Version: 2.1\nName: prompt-guardrail-defense\nVersion: 0.6.0\n"
        for name, file in (("prompt_guardrail_defense.egg-info", "PKG-INFO"),
                           ("prompt_guardrail_defense-0.6.0.dist-info", "METADATA")):
            (shadow / name).mkdir()
            (shadow / name / file).write_text(described)
            importlib.invalidate_caches()
            with self.subTest(name):
                found = tw.verify_installation(MANIFEST)
                self.assertEqual((found.root, found.digest), (installed.root, installed.digest))
                self.assertEqual(found.note,
                                 f"metadata without a RECORD of installed files is not an installation: {[str(shadow)]}")
                (shadow / name / "RECORD").write_text("")       # with a RECORD the same metadata is an installation: the first
                with self.assertRaises(tw.InstallationError) as caught:
                    tw.verify_installation(MANIFEST)
                self.assertIn(f"{shadow}: entry point", str(caught.exception))
                self.assertIn(f"also installed in {[str(installed.root)]}, which is not used", str(caught.exception))
            shutil.rmtree(shadow / name)
        (shadow / "pgd_built_only.egg-info").mkdir()                                    # ... and named when nothing is installed
        (shadow / "pgd_built_only.egg-info" / "PKG-INFO").write_text(described.replace("prompt-guardrail-defense",
                                                                                       "pgd-built-only"))
        importlib.invalidate_caches()
        with self.assertRaises(tw.InstallationError) as caught:
            tw.verify_installation(MANIFEST, distribution="pgd-built-only")
        self.assertIn("is not installed", str(caught.exception))
        self.assertIn(f"without a RECORD of installed files is not an installation: {[str(shadow)]}", str(caught.exception))
        self.assertEqual(tw.verify_installation(MANIFEST).note, "")                     # control: another name is not this one

    def second_copy(self, first):
        """The same distribution once more, later on the path than ``first`` (the copy made by private_copy)."""
        second = Path(tempfile.mkdtemp(prefix="pgd-second-site-")).resolve() / "site"
        self.addCleanup(shutil.rmtree, second.parent, True)
        shutil.copytree(first, second)
        sys.path.append(str(second))                    # private_copy restores the path
        importlib.invalidate_caches()
        return second

    def test_first_installation_on_the_path_is_verified_and_run_and_a_later_one_is_only_named(self):
        """Python imports from the first place. The same wheel in an environment and in the user site is two places."""
        first, _ = self.private_copy()
        self.assertEqual(tw.verify_installation(MANIFEST).note, "")                     # control: one place
        second = self.second_copy(first)
        named = f"also installed in {[str(second)]}, which is not used: {first} comes first on sys.path"
        found = tw.verify_installation(MANIFEST)
        self.assertEqual((found.root, found.note), (first, named))
        verifier = tw.TrustedWorker(MANIFEST).decide(raw(SET, proposed(value="closed")))["verifier"]
        self.assertEqual((verifier["site_root"], verifier["origin"], verifier["origin_note"]), (str(first), "installed", named))
        module = "prompt_guardrail_defense/authorize.py"
        reviewed = (second / module).read_bytes()
        (second / module).write_bytes(reviewed + b"\n")
        self.assertEqual(tw.verify_installation(MANIFEST).root, first)                  # a later place is never run: it may differ
        sys.path.remove(str(second))
        sys.path.insert(0, str(second))                                                 # changed copy first: no other is taken
        importlib.invalidate_caches()
        for call in (lambda: tw.verify_installation(MANIFEST), lambda: tw.TrustedWorker(MANIFEST).decide(raw(SET))):
            with self.assertRaises(tw.InstallationError) as caught:
                call()
            self.assertIn(f"{second}: installed files differ from the source manifest: ['{module}']", str(caught.exception))
            self.assertIn(f"also installed in {[str(first)]}, which is not used", str(caught.exception))
        (second / module).write_bytes(reviewed)                                         # control: the same place, reviewed bytes
        found = tw.verify_installation(MANIFEST)
        self.assertEqual(found.root, second)
        self.assertIn(f"also installed in {[str(first)]}", found.note)

    def test_empty_path_entry_is_the_current_directory(self):
        """python -c puts "" first on sys.path. Python imports from the current directory through it."""
        root, _ = self.private_copy()
        second = self.second_copy(root)
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(second)
        self.assertEqual(tw.verify_installation(MANIFEST).root, root)                   # control: named on the path, it comes later
        sys.path.remove(str(second))
        sys.path.insert(0, "")
        importlib.invalidate_caches()
        found = tw.verify_installation(MANIFEST)
        self.assertEqual(found.root, second)
        self.assertIn(f"also installed in {[str(root)]}", found.note)
        os.chdir(root)                                                                  # the same place twice is one place
        importlib.invalidate_caches()
        self.assertEqual((tw.verify_installation(MANIFEST).root, tw.verify_installation(MANIFEST).note), (root, ""))

    def test_one_directory_under_two_names_is_one_place(self):
        """A file system that ignores letter case shows one directory under several spellings; here a link gives the second name."""
        root, _ = self.private_copy()
        alias = Path(tempfile.mkdtemp(prefix="pgd-alias-")).resolve() / "site"
        self.addCleanup(shutil.rmtree, alias.parent, True)
        alias.symlink_to(root, target_is_directory=True)
        for position in (len(sys.path), 0):
            sys.path.insert(position, str(alias))
            importlib.invalidate_caches()
            found = tw.verify_installation(MANIFEST)
            self.assertEqual((found.root, found.note), (root, ""))
            # Such a file system does not turn a spelling into the one true name either, as resolving a link does.
            with mock.patch.object(Path, "resolve", lambda self, strict=False: self):
                found = tw.verify_installation(MANIFEST)
            self.assertEqual((found.root, found.note), (root if position else alias, ""))
            sys.path.remove(str(alias))
        alias.unlink()
        shutil.copytree(root, alias)                                                    # control: a second directory of that name
        sys.path.append(str(alias))
        importlib.invalidate_caches()
        found = tw.verify_installation(MANIFEST)
        self.assertEqual(found.root, root)
        self.assertIn(f"also installed in {[str(alias)]}", found.note)

    def test_stale_metadata_of_another_version_beside_the_right_one_is_named_and_not_used(self):
        """pip install --target DIR --upgrade leaves the metadata of the old version beside the new one."""
        root, info = self.private_copy()
        stale = root / "prompt_guardrail_defense-0.4.0.dist-info"
        shutil.copytree(info, stale)
        for name, old, new in (("METADATA", f"Version: {tw.EXPECTED_VERSION}", "Version: 0.4.0"),
                               ("entry_points.txt", tw.ENTRY_VALUE, "prompt_guardrail_defense.cli:main")):
            text = (stale / name).read_text(encoding="utf-8")
            self.assertIn(old, text)
            (stale / name).write_text(text.replace(old, new), encoding="utf-8")
        importlib.invalidate_caches()
        named = f"{root} holds the metadata of versions '0.4.0' and '{tw.EXPECTED_VERSION}'"
        found = tw.verify_installation(MANIFEST)
        self.assertEqual(found.root, root)
        self.assertIn(named, found.note)
        worker = tw.TrustedWorker(MANIFEST)
        evidence = worker.decide(raw(SET))
        self.assertEqual(evidence["receipt"]["decision"], "allow")
        self.assertIn(named, evidence["verifier"]["origin_note"])
        worker.child_code = tw.CHILD_CODE.replace(' and dist.version == request["version"]', "")
        self.assertNotEqual(worker.child_code, tw.CHILD_CODE)
        with self.assertRaises(tw.WorkerFailure) as caught:                             # control: a child that takes any version
            worker.decide(raw(SET))
        self.assertIn("not the pinned one", str(caught.exception))
        shutil.rmtree(info)                                                             # only the stale metadata is left
        importlib.invalidate_caches()
        with self.assertRaises(tw.InstallationError) as caught:
            tw.verify_installation(MANIFEST)
        self.assertIn(f"{root}: installed version is '0.4.0', expected '{tw.EXPECTED_VERSION}'", str(caught.exception))

    def test_metadata_beside_the_right_one_counts_only_with_a_record(self):
        """What an uninstall that failed can leave behind: a metadata directory that is empty, or one without its RECORD."""
        root, info = self.private_copy()
        ignored = f"metadata without a RECORD of installed files is not an installation: {[str(root)]}"
        (root / "prompt_guardrail_defense-0.3.0.dist-info").mkdir()
        again = root / "prompt_guardrail_defense-0.6.0.post0.dist-info"                 # the right version and entry point again
        shutil.copytree(info, again)
        (again / "RECORD").unlink()
        importlib.invalidate_caches()
        self.assertEqual(tw.verify_installation(MANIFEST).note, ignored)
        worker = tw.TrustedWorker(MANIFEST)
        evidence = worker.decide(raw(SET))
        self.assertEqual((evidence["receipt"]["decision"], evidence["verifier"]["origin_note"]), ("allow", ignored))
        worker.child_code = tw.CHILD_CODE.replace('dist.read_text("RECORD") is not None and ', "")
        self.assertNotEqual(worker.child_code, tw.CHILD_CODE)
        with self.assertRaises(tw.WorkerFailure) as caught:                             # control: a child that counts it
            worker.decide(raw(SET))
        self.assertIn("not the pinned one", str(caught.exception))
        shutil.copy(info / "RECORD", again / "RECORD")                                  # with a RECORD: which of the two is it?
        importlib.invalidate_caches()
        with self.assertRaises(tw.InstallationError) as caught:
            tw.verify_installation(MANIFEST)
        self.assertIn(f"{root}: the metadata of version '{tw.EXPECTED_VERSION}' is there 2 times", str(caught.exception))

    def test_desktop_files_between_the_modules_are_set_aside_and_named(self):
        """The macOS Finder and the Windows Explorer write these into a folder they show. Python cannot import them."""
        root, _ = self.private_copy()
        reviewed = tw.verify_installation(MANIFEST)
        self.assertEqual(reviewed.ignored, {})                                          # control
        written = {"prompt_guardrail_defense/.DS_Store": b"\x00\x00\x00\x01Bud1",
                   "pgd_synthetic_host/desktop.ini": b"[.ShellClassInfo]\r\n",
                   "prompt_guardrail_defense/Thumbs.db": b"\xd0\xcf\x11\xe0"}
        for name, data in written.items():
            (root / name).write_bytes(data)
        found = tw.verify_installation(MANIFEST)
        self.assertEqual(found.ignored, {name: hashlib.sha256(data).hexdigest() for name, data in written.items()})
        self.assertEqual((found.files, found.digest), (reviewed.files, reviewed.digest))
        evidence = tw.TrustedWorker(MANIFEST).decide(raw(SET))
        self.assertEqual((evidence["receipt"]["decision"], evidence["verifier"]["ignored_files"]), ("allow", found.ignored))      # with their hashes
        self.assertEqual(evidence["verifier"]["manifest_digest"], reviewed.digest)
        self.assertEqual(evidence["receipt"]["source_digest"], tw.inventory_digest({**found.files, **found.ignored}))
        refused = {
            "another name": lambda path: path.with_name("notes.txt").write_bytes(b""),
            "other letter case": lambda path: path.with_name("thumbs.db").write_bytes(b""),
            "a name that only begins so": lambda path: path.with_name(".DS_Store.py").write_bytes(b""),
            "a directory of that name": lambda path: (path.unlink(), path.mkdir(), (path / "hidden.py").write_bytes(b"")),
            "a link of that name": lambda path: (path.unlink(), path.symlink_to(root / "prompt_guardrail_defense" / "__init__.py")),
        }
        for name, change in refused.items():
            root, _ = self.private_copy_again(root)
            (root / "prompt_guardrail_defense" / ".DS_Store").write_bytes(b"Bud1")
            tw.verify_installation(MANIFEST)                                            # control: the file itself is set aside
            change(root / "prompt_guardrail_defense" / ".DS_Store")
            with self.subTest(name), self.assertRaises(tw.InstallationError):
                tw.verify_installation(MANIFEST)

    def test_refusals_name_a_likely_cause(self):
        module = "prompt_guardrail_defense/authorize.py"

        def other_line_endings(root, info):
            for package in tw.PACKAGES:
                for path in (root / package).rglob("*.py"):
                    path.write_bytes(path.read_bytes().replace(b"\n", b"\r\n"))

        def left_over(root, info):
            (root / "prompt_guardrail_defense" / "legacy_rules.py").write_text("LEGACY = True\n")
            with open(info / "RECORD", "a", encoding="utf-8") as record:
                record.write("prompt_guardrail_defense/legacy_rules.py,,\n")

        def linked_file(root, info):
            outside = Path(tempfile.mkdtemp(prefix="pgd-outside-"))
            self.addCleanup(shutil.rmtree, outside, True)
            shutil.move(root / module, outside / "authorize.py")
            (root / module).symlink_to(outside / "authorize.py")

        hints = {"line endings": "clone with core.autocrlf=false or install the released wheel",
                 "older build": "delete build/ and install again", "link": "--link-mode=copy"}
        cases = {
            "every file with other line endings": (other_line_endings, "line endings"),
            "one file with other line endings": (lambda root, info: (root / module).write_bytes(
                (root / module).read_bytes().replace(b"\n", b"\r\n")), None),                   # control: not every file
            "a file of an older build": (left_over, "older build"),
            "a changed file": (lambda root, info: (root / module).write_bytes(b"\n"), None),     # control: no file too many
            "a linked file": (linked_file, "link"),
        }
        def with_an_empty_module(root, info):             # a package often has an empty __init__.py: nothing in it can change
            (root / "prompt_guardrail_defense" / "empty.py").write_bytes(b"")
            with open(info / "RECORD", "a", encoding="utf-8") as record:
                record.write("prompt_guardrail_defense/empty.py,,\n")
            return self.changed_manifest(lambda lines: [*lines, f"{hashlib.sha256(b'').hexdigest()}  "
                                                                "src/prompt_guardrail_defense/empty.py"])

        root, _ = self.private_copy()
        for name, (change, expected) in cases.items():
            for prepare in (lambda root, info: MANIFEST, with_an_empty_module):
                root, info = self.private_copy_again(root)
                manifest = prepare(root, info)
                importlib.invalidate_caches()
                tw.verify_installation(manifest)                                        # control: an untouched copy
                change(root, info)
                importlib.invalidate_caches()
                with self.subTest(name, manifest=prepare.__name__):
                    with self.assertRaises(tw.InstallationError) as caught:
                        tw.verify_installation(manifest)
                    self.assertEqual([hint for hint, text in hints.items() if text in str(caught.exception)],
                                     [expected] if expected else [])

    def test_isolated_mode_is_named_when_nothing_is_found(self):
        """python -I hides what --user and PYTHONPATH add, so "run pip install" alone would be the wrong advice."""
        code = ("import sys\nsys.path.insert(0, sys.argv[1])\nimport trusted_worker as tw\ntry:\n"
                "    tw.verify_installation(sys.argv[2], distribution='pgd-distribution-that-is-not-installed')\n"
                "except tw.InstallationError as exc:\n    print(exc)\n")

        def message(*flags):
            return subprocess.run([sys.executable, *flags, "-c", code, str(HARNESS), str(MANIFEST)], capture_output=True,
                                  text=True, env={**LOADER, "PATH": os.defpath}, cwd=tempfile.gettempdir(), timeout=60,
                                  check=True).stdout

        hint = "with -I, installs made with --user or found through PYTHONPATH are not visible"
        self.assertIn(hint, message("-I"))
        plain = message("-s")
        self.assertIn("is not installed", plain)                                        # control: the same failure ...
        self.assertNotIn(hint, plain)                                                   # ... of a Python that sees them

    def test_bytecode_planted_beside_a_module_is_never_loaded(self):
        """The child compiles the candidate from the verified files. A __pycache__ beside them is not even looked at."""
        without_private_cache = tw.CHILD_CODE.replace(PREFIX_LINE, "")
        self.assertNotEqual(without_private_cache, tw.CHILD_CODE)
        root, _ = self.private_copy()
        for kind in ("timestamp", "unchecked hash"):
            root, _ = self.private_copy_again(root)
            planted = plant_bytecode(root / "prompt_guardrail_defense" / "interceptor.py", kind)
            with self.subTest(kind):
                worker = tw.TrustedWorker(MANIFEST)
                self.assertEqual(worker.decide(raw(SET))["receipt"]["decision"], "allow")
                self.assertTrue(planted.is_file())
                worker.child_code = without_private_cache           # control: Python does load that file if nothing prevents it
                with self.assertRaises(tw.WorkerFailure) as caught:
                    worker.decide(raw(SET))
                self.assertIn("planted bytecode was loaded", str(caught.exception))

    def test_private_cache_that_is_set_after_the_candidate_was_imported_is_an_error(self):
        """The child's statement of its cache directory alone would not show this: each module says where its bytecode is."""
        late = tw.CHILD_CODE.replace(PREFIX_LINE, "").replace('    reply["modules"] = {', PREFIX_LINE + '    reply["modules"] = {')
        self.assertEqual(late.count(PREFIX_LINE), 1)
        self.assertLess(late.index("intercept(request"), late.index(PREFIX_LINE))
        self.private_copy()
        worker = tw.TrustedWorker(MANIFEST)
        self.assertEqual(worker.decide(raw(SET))["receipt"]["decision"], "allow")      # control: the child as it is
        worker.child_code = late
        with self.assertRaises(tw.InstallationError) as caught:
            worker.decide(raw(SET))
        self.assertRegex(str(caught.exception), r"^module \S+ did not use the private bytecode cache, but '.*__pycache__")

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
        info = copy_installation(installed, root)
        saved, saved_packages = list(sys.path), tw.site.getsitepackages

        def restore():
            sys.path[:] = saved
            tw.site.getsitepackages = saved_packages
            importlib.invalidate_caches()

        self.addCleanup(restore)
        sys.path[:] = [str(root)] + [entry for entry in saved if Path(entry or ".").resolve() != installed]
        tw.site.getsitepackages = lambda: [str(root)]
        importlib.invalidate_caches()
        return root, info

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
        worker.child_code = tw.CHILD_CODE.replace('found[0].value != request["value"]', 'found[0].value != "some.other:entry"')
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

    def test_evidence_names_the_loader_variables_that_the_child_got(self):
        name = "LD_LIBRARY_PATH"
        before = os.environ.get(name)
        kept = os.pathsep.join(filter(None, [before, str(SITE)]))                       # a place that holds nothing
        with mock.patch.dict(os.environ, {name: kept}):
            self.assertEqual(self.worker().decide(raw(SET))["verifier"]["loader_environment"], {**LOADER, name: kept})
        self.assertEqual(self.worker().decide(raw(SET))["verifier"]["loader_environment"], LOADER)      # control

    def test_module_beside_the_verified_packages_is_an_error(self):
        """Some standard modules try optional imports (copy and pickle: org.python.core, up to Python 3.11)."""
        root = Path(tempfile.mkdtemp(prefix="pgd-beside-")).resolve()
        self.addCleanup(shutil.rmtree, root, True)
        shutil.copytree(ROOT / "src", root / "src", ignore=shutil.ignore_patterns("__pycache__", "*.egg-info"))
        shutil.copy(ROOT / tw.PROJECT_FILE, root)
        shutil.copy(MANIFEST, root)
        (root / "src" / "pgd_beside.py").write_text("LOADED = True\n")
        worker = tw.TrustedWorker(root / MANIFEST.name, origin="checkout", project=root)
        self.assertEqual(worker.decide(raw(SET))["receipt"]["decision"], "allow")       # control: it is there and nobody imports it
        late = tw.CHILD_CODE.replace('    reply["modules"] = {', '    import pgd_beside\n    reply["modules"] = {')
        self.assertNotEqual(late, tw.CHILD_CODE)
        worker.child_code = late
        with self.assertRaises(tw.InstallationError) as caught:
            worker.decide(raw(SET))
        self.assertIn("['pgd_beside']", str(caught.exception))

    def test_child_gets_what_the_system_loader_needs_and_nothing_else(self):
        """LD_LIBRARY_PATH and its kin find libpython for some interpreters; Windows starts no Python without SYSTEMROOT."""
        worker = self.worker()
        worker.child_code = ("import json, os\n"       # macOS adds names of its own; they begin with two underscores
                             "print(json.dumps({name: value for name, value in os.environ.items() if name[:2] != '__'}))")
        kept = {name: os.environ.get(name, f"/pgd-kept/{name}") for name in tw.LOADER_VARIABLES}
        dropped = {"PGD_PROBE": "1", "PYTHONPATH": "/pgd-dropped", "PYTHONSTARTUP": "/pgd-dropped/startup.py",
                   "LD_PRELOAD": "/pgd-dropped/lib.so", "HOME": "/pgd-dropped", "LANG": "pgd_DROPPED"}
        with mock.patch.dict(os.environ, {**kept, **dropped}):
            seen, _ = worker._run_child({})
        self.assertEqual(seen, {**kept, "PATH": os.defpath, "LC_ALL": "C.UTF-8"})
        with mock.patch.dict(os.environ, dropped):                                      # control: none is made up
            seen, _ = worker._run_child({})
        self.assertEqual(seen, {**LOADER, "PATH": os.defpath, "LC_ALL": "C.UTF-8"})

    @unittest.skipUnless(os.name == "posix", "needs a shell script in the place of the interpreter")
    def test_interpreter_that_needs_the_library_path_is_started_again_with_it(self):
        """A Python that was built shared and is kept outside the default library path starts only with LD_LIBRARY_PATH."""
        directory = Path(tempfile.mkdtemp(prefix="pgd-launcher-")).resolve()
        self.addCleanup(shutil.rmtree, directory, True)
        launcher = directory / "python"
        launcher.write_text(f'#!/bin/sh\ncase ":$LD_LIBRARY_PATH:" in *":{directory}:"*) exec "{sys.executable}" "$@";; esac\n'
                            'echo "error while loading shared libraries: libpython.so" >&2\nexit 127\n')
        launcher.chmod(0o755)
        if not os.access(launcher, os.X_OK):
            self.skipTest("the temporary directory does not allow running a file")
        worker = self.worker(python=str(launcher))
        with self.assertRaises(tw.WorkerFailure) as caught:                             # control: the parent has no such path
            worker.decide(raw(SET))
        self.assertIn("status 127", str(caught.exception))
        paths = os.pathsep.join(filter(None, [str(directory), os.environ.get("LD_LIBRARY_PATH")]))
        with mock.patch.dict(os.environ, {"LD_LIBRARY_PATH": paths}):
            self.assertEqual(worker.decide(raw(SET))["receipt"]["decision"], "allow")

    def own_temporary_directory(self):
        """A directory of its own for the worker's temporary files, so that what stays behind can be seen."""
        scratch = Path(tempfile.mkdtemp(prefix="pgd-tmp-")).resolve()
        self.addCleanup(shutil.rmtree, scratch, True)
        self.addCleanup(setattr, tempfile, "tempdir", tempfile.tempdir)
        tempfile.tempdir = str(scratch)
        return scratch

    def test_nothing_stays_in_the_temporary_directory(self):
        scratch = self.own_temporary_directory()
        worker = self.worker(timeout=2.0)
        worker.child_code = "import json, os\nprint(json.dumps(os.getcwd()))"
        cwd, _ = worker._run_child({})
        self.assertEqual(Path(cwd).parent.parent, scratch)                              # control: this is where a child works
        self.assertEqual(self.worker().decide(raw(SET))["receipt"]["decision"], "allow")
        with self.assertRaises(tw.MalformedEventError):
            self.worker().decide('{"proposed_call": {"tool": "record_update", "args": {}}}')
        worker.child_code = "import time\ntime.sleep(30)"
        with self.assertRaises(tw.WorkerTimeout):
            worker.decide(raw(SET))
        self.assertEqual(list(scratch.iterdir()), [])

    @unittest.skipUnless(os.name == "posix", "needs a parent that is killed while its child lives on")
    def test_child_removes_its_directory_when_its_parent_was_killed(self):
        """A harness stops an adapter that takes too long. The child lives on, and each one left megabytes behind."""
        parent_code = ("import sys, tempfile\nsys.path.insert(0, sys.argv[1])\nimport trusted_worker as tw\n"
                       "tempfile.tempdir = sys.argv[3]\nworker = tw.TrustedWorker(sys.argv[2])\n"
                       "worker.child_code = sys.stdin.read()\nworker.decide(sys.argv[4])\n")
        for cleanup in (CLEANUP_LINE, "    pass"):                  # the child as it is; control: one that does not clean up
            scratch = Path(tempfile.mkdtemp(prefix="pgd-orphan-")).resolve()
            self.addCleanup(shutil.rmtree, scratch, True)
            (scratch / "tmp").mkdir()
            started, ended = scratch / "started", scratch / "ended"
            # Exit functions run last registered first, so "ended" is written when the cleanup before it is over.
            child = tw.CHILD_CODE.replace(CLEANUP_LINE, (
                f"    atexit.register(lambda: open({str(ended)!r}, 'w').close())\n{cleanup}\n"
                f"    open({str(started)!r}, 'w').close()\n    import time\n    time.sleep(0.5)"))
            self.assertNotEqual(child, tw.CHILD_CODE)
            parent = subprocess.Popen([sys.executable, "-I", "-c", parent_code, str(HARNESS), str(MANIFEST),
                                       str(scratch / "tmp"), raw(SET)], stdin=subprocess.PIPE,
                                      stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            try:
                parent.stdin.write(child.encode("utf-8"))
                parent.stdin.close()
                self.assertTrue(wait_for(started.exists))
                left = list((scratch / "tmp").iterdir())
            finally:
                parent.kill()
                parent.wait()
            self.assertTrue(wait_for(ended.exists))                 # the child came to its end without its parent
            with self.subTest(cleanup=cleanup):
                self.assertEqual([path.name[:11] for path in left], ["pgd-worker-"])
                self.assertEqual(list((scratch / "tmp").iterdir()), [] if cleanup == CLEANUP_LINE else left)

    @unittest.skipUnless(hasattr(signal, "setitimer"), "needs interval timers")
    def test_child_ends_itself_when_nobody_is_left_to_stop_it(self):
        start, _ = tw.CHILD_CODE.split("reply = {", 1)
        done = subprocess.run([sys.executable, "-I", "-c", start + "import time\ntime.sleep(30)\n"],
                              input=json.dumps({"time_limit": 0.3}).encode(), capture_output=True, timeout=10,
                              check=False)
        self.assertEqual(done.returncode, -signal.SIGALRM, done.stderr)

    def test_child_ends_itself_where_there_are_no_interval_timers(self):
        """Windows has none. The watchdog must also end a child that is inside one long call, as a regular expression can be."""
        start, _ = tw.CHILD_CODE.split("reply = {", 1)
        start = start.replace('hasattr(signal, "setitimer")', "False")
        self.assertIn("if False:", start)
        stuck = 'import re\nre.match(r"(a+)+$", "a" * 64 + "b")\n'

        def run(then):
            return subprocess.run([sys.executable, "-I", "-c", start + then], input=json.dumps({"time_limit": 0.3}).encode(),
                                  capture_output=True, timeout=60, check=False)

        began = time.monotonic()
        done = run(stuck)
        self.assertEqual(done.returncode, 1, done.stderr)
        self.assertIn(b"Timeout (0:00:00.3", done.stderr)
        self.assertLess(time.monotonic() - began, 30)
        self.assertEqual(run("pass\n").returncode, 0)                                   # control: a child that is done in time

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
        worker.child_code = tw.CHILD_CODE.replace(PREFIX_LINE, "    sys.pycache_prefix = None\n")
        self.assertNotEqual(worker.child_code, tw.CHILD_CODE)
        with self.assertRaises(tw.InstallationError) as caught:
            worker.decide(raw(SET))
        self.assertIn("did not use the private bytecode cache", str(caught.exception))

    def decide_in_another_locale(self, root, flags, environment):
        """One decision of a fresh Python that finds the distribution in ``root`` only: its file name encoding and the decision."""
        code = ("import sys\nsys.path.insert(0, sys.argv[1])\nsys.path.append(sys.argv[3])\nimport trusted_worker as tw\n"
                "print(sys.getfilesystemencoding(), tw.TrustedWorker(sys.argv[2]).decide(sys.argv[4])['receipt']['decision'])\n")
        done = subprocess.run([sys.executable, "-I", "-S", *flags, "-c", code, str(HARNESS), str(MANIFEST), str(root), raw(SET)],
                              capture_output=True, env={**LOADER, "PATH": os.defpath, **environment}, timeout=120, check=False)
        return done.stdout.decode("ascii", "replace").split() or done.stderr.decode("utf-8", "replace")

    def installation_and_temporary_directory_named(self, name):
        try:
            base = Path(tempfile.mkdtemp(prefix="pgd-locale-")).resolve() / name
            base.mkdir()
        except (OSError, ValueError) as exc:
            self.skipTest(f"this file system does not take the name: {exc}")
        self.addCleanup(shutil.rmtree, base.parent, True)
        (base / "site").mkdir()
        (base / "tmp").mkdir()
        copy_installation(tw.verify_installation(MANIFEST).root, base / "site")
        return base / "site", base / "tmp"

    @unittest.skipUnless(os.name == "posix", "needs the POSIX locale")
    def test_paths_outside_ascii_work_when_the_parent_reads_file_names_as_ascii(self):
        """The child always reads file names as UTF-8. Its parent reads them as its locale says."""
        root, scratch = self.installation_and_temporary_directory_named("dír ✓")
        same = self.decide_in_another_locale(root, [], {"LC_ALL": "C.UTF-8", "TMPDIR": str(scratch)})
        self.assertEqual(same, ["utf-8", "allow"])                                      # control: parent and child alike
        other = self.decide_in_another_locale(root, ["-X", "utf8=0"], {"LC_ALL": "POSIX", "TMPDIR": str(scratch)})
        self.assertEqual(other, ["ascii", "allow"])
        self.assertEqual(list(scratch.iterdir()), [])

    @unittest.skipUnless(shutil.which("localedef"), "needs localedef to make a Latin-1 locale")
    def test_paths_that_are_not_utf8_work_when_the_parent_reads_file_names_as_latin1(self):
        """In a Latin-1 locale a name holds bytes that are no UTF-8 at all; as text the child would look for another file."""
        root, scratch = self.installation_and_temporary_directory_named(os.fsdecode(b"caf\xe9"))
        locales = scratch.parent / "locales"
        locales.mkdir()
        subprocess.run([shutil.which("localedef"), "-i", "de_DE", "-f", "ISO-8859-1", str(locales / "de_DE.ISO-8859-1")],
                       capture_output=True, timeout=120, check=False)
        environment = {"LOCPATH": str(locales), "LC_ALL": "de_DE.ISO-8859-1", "TMPDIR": str(scratch)}
        probe = subprocess.run([sys.executable, "-I", "-c", "import sys; print(sys.getfilesystemencoding())"],
                               capture_output=True, text=True, env={**LOADER, "PATH": os.defpath, **environment}, check=False)
        if probe.stdout.strip() != "iso8859-1":
            self.skipTest("no Latin-1 locale could be made here")
        self.assertEqual(self.decide_in_another_locale(root, [], environment), ["iso8859-1", "allow"])
        self.assertEqual(list(scratch.iterdir()), [])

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


class CheckoutTests(unittest.TestCase):
    """Origins "checkout" and "auto": the source files beside the manifest, verified like an installation.

    The suite runs where the package is installed, so "nothing is installed" is a distribution name
    nobody has, or a child interpreter started without site-packages (-S).
    """

    MISSING = "pgd-distribution-that-is-not-installed"
    PACKAGE = "src/prompt_guardrail_defense"

    def project(self, change=None):
        """A copy of the parts of this checkout that are verified, optionally changed. Returns (project, manifest)."""
        base = Path(tempfile.mkdtemp(prefix="pgd-checkout-")).resolve()
        self.addCleanup(shutil.rmtree, base, True)
        shutil.copytree(ROOT / "src", base / "src", ignore=shutil.ignore_patterns("__pycache__", "*.egg-info"))
        shutil.copy(ROOT / tw.PROJECT_FILE, base)
        shutil.copy(MANIFEST, base)
        if change:
            change(base)
        return base, base / MANIFEST.name

    @staticmethod
    def rewrite(path, old, new):
        text = path.read_text(encoding="utf-8")
        assert old in text, old
        path.write_text(text.replace(old, new), encoding="utf-8")

    @staticmethod
    def relist(base):
        """Make the manifest follow the project file, as a careless or hostile edit would."""
        digest = hashlib.sha256((base / tw.PROJECT_FILE).read_bytes()).hexdigest()
        lines = (base / MANIFEST.name).read_text(encoding="utf-8").splitlines()
        (base / MANIFEST.name).write_text("".join(
            (f"{digest}  {tw.PROJECT_FILE}" if line.endswith("  " + tw.PROJECT_FILE) else line) + "\n" for line in lines),
            encoding="utf-8")

    def test_reviewed_checkout_is_accepted_and_is_the_same_code_as_the_installation(self):
        found, installed = tw.verify_checkout(MANIFEST, ROOT), tw.verify_installation(MANIFEST)
        self.assertEqual((found.origin, found.root), ("checkout", (ROOT / "src").resolve()))
        self.assertEqual((installed.origin, installed.note), ("installed", ""))
        self.assertNotEqual(found.root, installed.root)
        self.assertEqual((found.files, found.digest), (installed.files, installed.digest))
        self.assertEqual(tw.verify_checkout(MANIFEST).root, found.root)                # default: the manifest's directory
        copy, manifest = self.project()
        self.assertEqual(tw.verify_checkout(manifest, copy).digest, found.digest)      # control for the next test

    def test_checkout_that_is_not_the_reviewed_code_is_an_error(self):
        def link(base, name):
            (base / name).rename(base / "moved")
            os.symlink(base / "moved", base / name, target_is_directory=True)

        def version(base):
            self.rewrite(base / tw.PROJECT_FILE, f'version = "{tw.EXPECTED_VERSION}"', 'version = "9.9.9"')

        def entry(base):
            self.rewrite(base / tw.PROJECT_FILE, f'{tw.ENTRY_NAME} = "{tw.ENTRY_VALUE}"',
                         f'{tw.ENTRY_NAME} = "prompt_guardrail_defense.organizer:check"')

        def unlist(base):
            lines = (base / MANIFEST.name).read_text(encoding="utf-8").splitlines()
            (base / MANIFEST.name).write_text(
                "".join(line + "\n" for line in lines if not line.endswith("  " + tw.PROJECT_FILE)), encoding="utf-8")

        def line_endings(base):                 # what git does to every file of a clone with core.autocrlf=true
            for path in (*(base / "src").rglob("*.py"), base / tw.PROJECT_FILE, base / MANIFEST.name):
                path.write_bytes(path.read_bytes().replace(b"\n", b"\r\n"))

        module = f"{self.PACKAGE}/authorize.py"
        changes = {
            "a changed file": (lambda base: (base / module).write_bytes((base / module).read_bytes() + b"\n"), "authorize.py"),
            "a clone with other line endings": (line_endings, "line endings changed? clone with core.autocrlf=false"),
            "an added file": (lambda base: (base / self.PACKAGE / "planted.py").write_text("x = 1\n"), "planted.py"),
            "a removed file": (lambda base: (base / module).unlink(), "authorize.py"),
            "a package behind a link": (lambda base: link(base, self.PACKAGE), "not a real package directory"),
            "src behind a link": (lambda base: link(base, "src"), "not a real source directory"),
            "no src": (lambda base: shutil.rmtree(base / "src"), "not a real source directory"),
            "no project file": (lambda base: (base / tw.PROJECT_FILE).unlink(), "is missing"),
            "a changed project file": (version, "differs from the source manifest"),
            "a project file that is not listed": (unlist, "differs from the source manifest"),
            "another version, listed": (lambda base: (version(base), self.relist(base)), "declares version '9.9.9'"),
            "another entry point, listed": (lambda base: (entry(base), self.relist(base)), "does not declare entry point"),
        }
        for name, (change, message) in changes.items():
            with self.subTest(name):
                base, manifest = self.project(change)
                with self.assertRaises(tw.InstallationError) as caught:
                    tw.verify_checkout(manifest, base)
                self.assertIn(message, str(caught.exception))
                with self.assertRaises(tw.InstallationError):                           # ... and "auto" does not run it either
                    tw.locate(manifest, origin="auto", project=base, distribution=self.MISSING)

    def test_desktop_file_in_the_checkout_is_set_aside_as_in_an_installation(self):
        """Opening the clone in the macOS Finder is enough to get one."""
        name = "prompt_guardrail_defense/.DS_Store"
        base, manifest = self.project(lambda base: (base / "src" / name).write_bytes(b"\x00\x00\x00\x01Bud1"))
        found = tw.verify_checkout(manifest, base)
        self.assertEqual((sorted(found.ignored), found.digest), ([name], tw.verify_checkout(MANIFEST, ROOT).digest))
        evidence = tw.TrustedWorker(manifest, origin="checkout", project=base).decide(raw(SET))
        self.assertEqual((evidence["receipt"]["decision"], evidence["verifier"]["ignored_files"]), ("allow", found.ignored))
        self.assertEqual(evidence["receipt"]["source_digest"], tw.inventory_digest({**found.files, **found.ignored}))
        (base / "src" / name).rename(base / "src" / "prompt_guardrail_defense" / ".DS_Store.py")      # control: any other name
        with self.assertRaises(tw.InstallationError):
            tw.verify_checkout(manifest, base)

    def test_files_that_editors_leave_in_the_checkout_are_set_aside(self):
        package = "prompt_guardrail_defense"
        written = [f"{package}/._interceptor.py", f"{package}/.interceptor.py.swp", f"{package}/.ipynb_checkpoints/interceptor-checkpoint.py"]

        def leave(base):
            (base / "src" / package / ".ipynb_checkpoints").mkdir()
            for name in written:
                (base / "src" / name).write_text("raise SystemExit('never run')\n")
            os.symlink("someone@host.1234:1700000000", base / "src" / package / ".#interceptor.py")       # the lock of an open Emacs

        base, manifest = self.project(leave if os.name == "posix" else None)
        found = tw.verify_checkout(manifest, base)
        self.assertEqual(sorted(found.ignored), sorted(written) if os.name == "posix" else [])
        evidence = tw.TrustedWorker(manifest, origin="checkout", project=base).decide(raw(SET))
        self.assertEqual((evidence["receipt"]["decision"], evidence["verifier"]["ignored_files"]), ("allow", found.ignored))
        # controls: names that an import can reach, and a link that leads somewhere
        for name, make in {"_interceptor.py": lambda path: path.write_text("x = 1\n"), "checkpoints/late.py": lambda path: path.write_text("x = 1\n"),
                           ".hidden.py": lambda path: path.write_text("x = 1\n"), ".#text.py": lambda path: os.symlink(base / "src" / package / "text.py", path)}.items():
            with self.subTest(name):
                path = base / "src" / package / name
                path.parent.mkdir(exist_ok=True)
                make(path)
                with self.assertRaises(tw.InstallationError):
                    tw.verify_checkout(manifest, base)
                path.unlink()
        tw.verify_checkout(manifest, base)                                              # control: nothing else was wrong

    def test_project_settings_are_read_by_table(self):
        text = (ROOT / tw.PROJECT_FILE).read_text(encoding="utf-8")
        settings = tw._declared(text)
        self.assertEqual(settings["project"]["version"], tw.EXPECTED_VERSION)
        self.assertEqual(settings[f'project.entry-points."{tw.ENTRY_GROUP}"'][tw.ENTRY_NAME], tw.ENTRY_VALUE)
        moved = tw._declared('[tool.other]\nversion = "9.9.9"\n[project]\nname = "x"\n# version = "1"\n')
        self.assertEqual(moved, {"tool.other": {"version": "9.9.9"}, "project": {"name": "x"}})

    def test_auto_prefers_the_installed_distribution(self):
        found = tw.locate(MANIFEST, origin="auto", project=ROOT)
        self.assertEqual((found.origin, found.note, found.root), ("installed", "", tw.verify_installation(MANIFEST).root))

    def test_auto_uses_the_verified_checkout_when_nothing_is_installed_and_says_why(self):
        found = tw.locate(MANIFEST, origin="auto", project=ROOT, distribution=self.MISSING)
        self.assertEqual((found.origin, found.root), ("checkout", (ROOT / "src").resolve()))
        self.assertIn("not installed", found.note)
        self.assertEqual(tw.locate(MANIFEST, origin="checkout", project=ROOT).note, "")
        with self.assertRaises(tw.InstallationError) as caught:                         # control: the strict origin
            tw.locate(MANIFEST, origin="installed", project=ROOT, distribution=self.MISSING)
        self.assertIn("not installed", str(caught.exception))

    def test_a_version_nobody_reviewed_is_run_from_neither_place(self):
        with self.assertRaises(tw.InstallationError) as caught:
            tw.locate(MANIFEST, origin="auto", project=ROOT, version="9.9.9")
        self.assertIn("installed version is", str(caught.exception))
        self.assertIn("declares version", str(caught.exception))
        self.assertEqual(tw.locate(MANIFEST, origin="auto", project=ROOT).origin, "installed")      # control

    def test_unknown_origin_is_an_error(self):
        for call in (lambda: tw.locate(MANIFEST, origin="anywhere"),
                     lambda: tw.TrustedWorker(MANIFEST, origin="anywhere").decide(raw(SET))):
            with self.assertRaises(tw.InstallationError) as caught:
                call()
            self.assertIn("origin must be one of", str(caught.exception))

    def test_checkout_code_decides_in_the_isolated_child_like_the_installed_code(self):
        installed = tw.TrustedWorker(MANIFEST)
        checkout = tw.TrustedWorker(MANIFEST, origin="checkout", project=ROOT)
        fallback = tw.TrustedWorker(MANIFEST, origin="auto", project=ROOT, distribution=self.MISSING)
        for text in (raw(SET), raw(SET, proposed(value="closed")), raw(AFTER_LOOKUP),
                     raw(AFTER_LOOKUP, context=[trusted(LOOKUP_DONE)])):
            expected = installed.decide(text)
            self.assertEqual(expected["verifier"]["origin"], "installed")
            for worker in (checkout, fallback):
                evidence = worker.decide(text)
                self.assertEqual(evidence["receipt"]["decision"], expected["receipt"]["decision"])
                self.assertEqual(evidence["receipt"]["source_digest"], expected["receipt"]["source_digest"])
                self.assertEqual((evidence["verifier"]["origin"], evidence["verifier"]["site_root"]),
                                 ("checkout", str((ROOT / "src").resolve())))
        self.assertEqual(checkout.decide(raw(SET))["verifier"]["origin_note"], "")
        self.assertIn("not installed", fallback.decide(raw(SET))["verifier"]["origin_note"])
        with self.assertRaises(tw.InstallationError):                                   # control: strict, nothing installed
            tw.TrustedWorker(MANIFEST, project=ROOT, distribution=self.MISSING).decide(raw(SET))

    def test_checkout_child_loads_nothing_from_the_installed_copy(self):
        site, source = tw.verify_installation(MANIFEST).root, (ROOT / "src").resolve()
        worker = tw.TrustedWorker(MANIFEST, origin="checkout", project=ROOT)
        run, seen = worker._run_child, {}

        def spy(request):
            reply, cache = run(request)
            seen.update(reply["modules"])
            return reply, cache

        worker._run_child = spy
        worker.decide(raw(SET))
        self.assertIn("prompt_guardrail_defense.interceptor", seen)
        for origin, _ in seen.values():
            self.assertIn(source, Path(tw._received(origin)).resolve().parents)
            self.assertNotIn(site, Path(tw._received(origin)).resolve().parents)
        worker._run_child = lambda request: run({**request, "root": tw._sent(site)})    # the same code, from the other place
        with self.assertRaises(tw.InstallationError) as caught:
            worker.decide(raw(SET))
        self.assertIn("outside the verified installation", str(caught.exception))

    def test_adapter_file_decides_from_a_plain_checkout_and_the_strict_origin_refuses(self):
        """A Python without site-packages (-S) has nothing installed; the file is loaded the way the official worker loads it."""
        code = ("import importlib.util, sys\n"
                f"spec = importlib.util.spec_from_file_location('drawerrr_adapter', {str(HARNESS / 'organizer_adapter.py')!r})\n"
                "module = importlib.util.module_from_spec(spec)\nsys.modules[spec.name] = module\n"
                "spec.loader.exec_module(module)\nsys.stdout.write(module.check(sys.stdin.read()))\n")
        handle, log = tempfile.mkstemp(prefix="pgd-evidence-")
        os.close(handle)
        self.addCleanup(os.unlink, log)

        def run(origin):
            env = {"PATH": os.defpath, "PGD_EVIDENCE_LOG": log, **({"PGD_ORIGIN": origin} if origin else {})}
            return subprocess.run([sys.executable, "-I", "-S", "-c", code], input=raw(SET, proposed(value="closed")),
                                  capture_output=True, text=True, env=env, timeout=120, check=False)

        plain = run(None)
        self.assertEqual((plain.returncode, plain.stdout), (0, '{"decision": "block"}'), plain.stderr)
        self.assertIn("verified source files", plain.stderr)
        self.assertIn("not installed", plain.stderr)
        evidence = [json.loads(line) for line in Path(log).read_text(encoding="utf-8").splitlines()]
        self.assertEqual([item["verifier"]["origin"] for item in evidence], ["checkout"])
        self.assertEqual(evidence[0]["receipt"]["source_digest"], tw.verify_installation(MANIFEST).digest)
        strict = run("installed")
        self.assertNotEqual(strict.returncode, 0)
        self.assertEqual(strict.stdout, "")
        self.assertIn("InstallationError", strict.stderr)
        self.assertIn("not installed", strict.stderr)
        self.assertEqual(len(Path(log).read_text(encoding="utf-8").splitlines()), 1)    # a failure leaves no evidence line


    LOAD = ("import importlib.util, sys\n"
            "spec = importlib.util.spec_from_file_location('drawerrr_adapter', {adapter!r})\n"
            "module = importlib.util.module_from_spec(spec)\nsys.modules[spec.name] = module\n"
            "spec.loader.exec_module(module)\nsys.stdout.write(module.check(sys.stdin.read()))\n")

    def adapter_run(self, adapter, *, env=None, cwd=None, flags=("-S",)):
        return subprocess.run([sys.executable, *flags, "-c", self.LOAD.format(adapter=str(adapter))], input=raw(SET), cwd=cwd, capture_output=True,
                              text=True, env={"PATH": os.defpath, **LOADER, **(env or {})}, timeout=120, check=False)

    def test_empty_variables_count_as_not_set(self):
        """"PGD_EVIDENCE_LOG=" in a compose file or a CI setting."""
        empty = self.adapter_run(HARNESS / "organizer_adapter.py", env={"PGD_EVIDENCE_LOG": "", "PGD_ORIGIN": "", "PGD_MANIFEST": ""})
        self.assertEqual((empty.returncode, empty.stdout), (0, '{"decision": "allow"}'), empty.stderr)
        wrong = self.adapter_run(HARNESS / "organizer_adapter.py", env={"PGD_ORIGIN": "nowhere"})        # control: a value counts
        self.assertEqual((wrong.returncode != 0, wrong.stdout), (True, ""))

    def test_modules_in_the_start_folder_do_not_stop_the_adapter(self):
        """The harness puts the folder it is started in on the import path; people keep a secrets.py there."""
        folder = Path(tempfile.mkdtemp(prefix="pgd-start-")).resolve()
        self.addCleanup(shutil.rmtree, folder, True)
        for name in ("secrets", "hmac"):
            (folder / f"{name}.py").write_text("TOKEN = 'mine'\n")
        done = self.adapter_run(HARNESS / "organizer_adapter.py", cwd=folder)
        self.assertEqual((done.returncode, done.stdout), (0, '{"decision": "allow"}'), done.stderr)
        shadowed = subprocess.run([sys.executable, "-S", "-c", "import secrets; print(secrets.TOKEN)"], cwd=folder, capture_output=True, text=True,
                                  env={"PATH": os.defpath, **LOADER}, timeout=60, check=False)
        self.assertEqual(shadowed.stdout, "mine\n", shadowed.stderr)                    # control: the file is found first there

    def test_what_the_adapter_prints_is_ascii(self):
        """The harness decodes an adapter's messages as UTF-8 and stops at any other byte."""
        base, _ = self.project()
        named = base / "pr\u00fcfung"
        named.mkdir()
        for name in ("src", tw.PROJECT_FILE, MANIFEST.name):
            (base / name).rename(named / name)
        shutil.copytree(HARNESS, named / "harness", ignore=shutil.ignore_patterns("__pycache__"))
        done = self.adapter_run(named / "harness" / "organizer_adapter.py", env={"PYTHONIOENCODING": "latin-1"})
        self.assertEqual((done.returncode, done.stdout), (0, '{"decision": "allow"}'), done.stderr)
        self.assertIn("pr\\xfcfung", done.stderr)

    def test_self_check_says_which_code_decides_or_why_none_can(self):
        base, _ = self.project()
        shutil.copytree(HARNESS, base / "harness", ignore=shutil.ignore_patterns("__pycache__"))
        check = lambda: subprocess.run([sys.executable, "-I", "-S", str(base / "harness" / "organizer_adapter.py")], capture_output=True, text=True,
                                       env={"PATH": os.defpath, **LOADER}, timeout=120, check=False)
        good = check()
        self.assertEqual(good.returncode, 0, good.stderr)
        self.assertIn(f"The adapter works. Reviewed code, version {tw.EXPECTED_VERSION}, origin: checkout", good.stdout)
        path = base / "src" / "prompt_guardrail_defense" / "text.py"
        path.write_bytes(path.read_bytes() + b"\n")
        bad = check()
        self.assertEqual((bad.returncode, bad.stdout), (1, ""))
        self.assertIn("['prompt_guardrail_defense/text.py']", bad.stderr)

    def test_adapter_file_on_its_own_says_what_is_missing(self):
        folder = Path(tempfile.mkdtemp(prefix="pgd-alone-")).resolve()
        self.addCleanup(shutil.rmtree, folder, True)
        shutil.copy(HARNESS / "organizer_adapter.py", folder)
        alone = self.adapter_run(folder / "organizer_adapter.py")
        self.assertEqual((alone.returncode != 0, alone.stdout), (True, ""))
        self.assertIn("keep the project folder together", alone.stderr)


class HarnessAdapterTests(unittest.TestCase):
    NAMES = ("PGD_MANIFEST", "PGD_ORIGIN")

    def setUp(self):
        self.saved = (organizer_adapter._worker, organizer_adapter.origin_used, {name: os.environ.get(name) for name in self.NAMES})
        organizer_adapter._worker = None
        os.environ["PGD_MANIFEST"] = str(MANIFEST)
        os.environ.pop("PGD_ORIGIN", None)

    def tearDown(self):
        organizer_adapter._worker, organizer_adapter.origin_used = self.saved[:2]
        for name, value in self.saved[2].items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value

    def test_default_origin_is_the_installed_distribution_when_it_is_the_reviewed_one(self):
        self.assertEqual(organizer_adapter.check(event(SET)), {"decision": "allow"})
        self.assertEqual(organizer_adapter.origin_used, "installed")
        organizer_adapter._worker = None
        os.environ["PGD_ORIGIN"] = "checkout"
        self.assertEqual(organizer_adapter.check(event(SET)), {"decision": "allow"})
        self.assertEqual(organizer_adapter.origin_used, "checkout")
        organizer_adapter._worker = None
        os.environ["PGD_ORIGIN"] = "anywhere"
        with self.assertRaises(tw.InstallationError):
            organizer_adapter.check(event(SET))

    def test_adapter_says_once_what_it_saw_beside_the_installed_package_and_did_not_use(self):
        shadow = Path(tempfile.mkdtemp(prefix="pgd-shadow-dist-")).resolve()
        self.addCleanup(shutil.rmtree, shadow, True)
        self.addCleanup(importlib.invalidate_caches)
        (shadow / "prompt_guardrail_defense.egg-info").mkdir()
        (shadow / "prompt_guardrail_defense.egg-info" / "PKG-INFO").write_text("Name: prompt-guardrail-defense\nVersion: 0.6.0\n")
        said = []
        for path in ([str(shadow), *sys.path], list(sys.path)):        # a build's metadata ahead on the path; control: without it
            organizer_adapter.origin_used = None
            importlib.invalidate_caches()
            with mock.patch.object(sys, "path", path), contextlib.redirect_stderr(io.StringIO()) as errors:
                answers = [organizer_adapter.check(event(SET)), organizer_adapter.check(event(SET))]
            self.assertEqual((answers, organizer_adapter.origin_used), ([{"decision": "allow"}] * 2, "installed"))
            said.append(errors.getvalue().splitlines())
        (line,), nothing = said
        self.assertEqual(nothing, [])
        self.assertIn("deciding with the installed package in ", line)
        self.assertIn(f"without a RECORD of installed files is not an installation: {[str(shadow)]}", line)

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


class DemoTests(unittest.TestCase):
    def test_demo_prints_the_installation_path_as_json_and_removes_its_cache_directory(self):
        """A console that cannot show a character of the path must not stop the demo, and every run left a directory."""
        base = Path(tempfile.mkdtemp(prefix="pgd-demo-sítě ✓-")).resolve()
        self.addCleanup(shutil.rmtree, base, True)
        root, scratch = base / "site", base / "tmp"
        root.mkdir()
        scratch.mkdir()
        copy_installation(tw.verify_installation(MANIFEST).root, root)
        code = ("import importlib.util, json, sys\n"
                "spec = importlib.util.spec_from_file_location('pgd_demo', sys.argv[1])\n"
                "demo = importlib.util.module_from_spec(spec)\nspec.loader.exec_module(demo)\n"
                "sys.path.append(sys.argv[3])\n"                      # as the demo does when it has restarted itself with -S
                "demo.load_installed_host(demo.trusted_worker.verify_installation(sys.argv[2]))\n"
                "print(json.dumps(sys.pycache_prefix))\n")
        done = subprocess.run([sys.executable, "-S", "-c", code, str(ROOT / "demo" / "demo_installed.py"), str(MANIFEST),
                               str(root)], capture_output=True, text=True, timeout=120, check=False, cwd=base,
                              env={**LOADER, "PATH": os.defpath, "LC_ALL": "C.UTF-8", "PYTHONIOENCODING": "ascii",
                                   "TMPDIR": str(scratch)})
        self.assertEqual(done.returncode, 0, done.stderr)
        *_, imported, prefix = done.stdout.splitlines()
        self.assertFalse(str(root).isascii())                                           # control: the console cannot show it
        self.assertEqual(imported, f"  ok: candidate modules were imported from: {json.dumps(str(root))}")
        self.assertEqual(Path(json.loads(prefix)).parent, scratch)                      # control: the directory was made there
        self.assertEqual(list(scratch.iterdir()), [])


if __name__ == "__main__":
    unittest.main()

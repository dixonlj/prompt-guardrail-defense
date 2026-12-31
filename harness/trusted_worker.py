"""Trusted verifier and process-isolated transport for the installed interceptor.

Standard library only. This module never imports the candidate package. It

  1. checks WHAT is installed: one distribution, the expected version, the pinned
     entry point, not an editable install, and every installed package file equal to
     the reviewed source manifest, with no extra file beside them;
  2. runs the installed entry point in a fresh child interpreter that ignores the
     current directory, PYTHONPATH and the user site (-I) and all startup files (-S),
     and uses a private, empty bytecode cache, so a stale or planted __pycache__ file
     is never loaded;
  3. validates the child's receipt against values this process computed itself.

Whatever goes wrong is raised as an EvaluationError. Nothing here ever turns a
failure into "block".

What this does not prove: see SECURITY.md, "Receipts and what they prove".
"""

from __future__ import annotations

import hashlib
import importlib.machinery
import json
import os
import secrets
import shutil
import site
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from importlib import metadata
from pathlib import Path
from typing import Any, Mapping

DISTRIBUTION = "prompt-guardrail-defense"
EXPECTED_VERSION = "0.5.0"
ENTRY_GROUP = "prompt_guardrail_defense.interceptors"
ENTRY_NAME = "record-guard"
ENTRY_VALUE = "prompt_guardrail_defense.interceptor:intercept"
ENTRY_POINT = f"{ENTRY_GROUP}:{ENTRY_NAME}={ENTRY_VALUE}"
ENTRY_MODULE = ENTRY_VALUE.split(":")[0]
PACKAGES = ("pgd_synthetic_host", "prompt_guardrail_defense")
CONSOLE_SCRIPTS = ("pgd-check", "pgd-check.exe")
DECISIONS = ("allow", "block", "ask")
STANDARD_META_PATH = ["BuiltinImporter", "FrozenImporter", "PathFinder"]


class EvaluationError(Exception):
    """No decision was produced. Must be reported as an error, never scored as a block."""


class InstallationError(EvaluationError):
    """The installed candidate is missing or is not the reviewed one."""


class MalformedEventError(EvaluationError):
    """The event is not valid transport input."""


class WorkerFailure(EvaluationError):
    """The child process failed or broke its contract."""


class WorkerTimeout(WorkerFailure):
    """The child process did not answer in time."""


class ReceiptError(EvaluationError):
    """The child's evidence is missing or inconsistent with what was observed."""


@dataclass(frozen=True)
class Installation:
    root: Path                  # the site-packages directory holding the packages
    files: Mapping[str, str]    # "package/module.py" -> sha256
    digest: str                 # digest of the whole inventory
    startup_code: tuple[str, ...] = ()      # files that run code when this Python starts; the child ignores them


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def inventory_digest(files: Mapping[str, str]) -> str:
    return _sha256("".join(f"{files[name]}  {name}\n" for name in sorted(files)).encode("utf-8"))


def read_manifest(path: str | os.PathLike) -> dict[str, str]:
    """Package files listed in a sha256sum-format source manifest, keyed without 'src/'."""
    files: dict[str, str] = {}
    try:
        lines = Path(path).read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError) as exc:
        raise InstallationError(f"cannot read the source manifest: {exc}") from exc
    for line in lines:
        digest, _, name = line.partition("  ")
        name = name.removeprefix("./")
        parts = name.split("/")
        if len(parts) >= 3 and parts[0] == "src" and parts[1] in PACKAGES:
            if len(digest) != 64 or any(ch not in "0123456789abcdef" for ch in digest):
                raise InstallationError(f"manifest line for {name} has no SHA-256")
            files[name[len("src/"):]] = digest
    if not files:
        raise InstallationError("the source manifest lists no package files")
    return files


def _installed_files(root: Path) -> dict[str, str]:
    files: dict[str, str] = {}
    for package in PACKAGES:
        base = root / package
        if base.is_symlink() or not base.is_dir():
            raise InstallationError(f"{base} is not a real package directory")
        for path in sorted(base.rglob("*")):
            relative = path.relative_to(root)
            if "__pycache__" in relative.parts:
                continue        # never loaded: the child uses a private bytecode cache
            if path.is_symlink():
                raise InstallationError(f"{path} is a symbolic link")
            if path.is_file():
                files[relative.as_posix()] = _sha256(path.read_bytes())
    return files


def startup_code(root: Path) -> tuple[str, ...]:
    """Files that run code when an interpreter starts, such as those of setuptools, virtualenv or uv.

    They cannot reach the decision, because the child runs with -S. They did run in this process.
    """
    found: dict[str, None] = {}
    for directory in sorted({*site.getsitepackages(), str(root)}):
        base = Path(directory)
        if not base.is_dir():
            continue
        places = [directory]
        for pth in sorted(base.glob("*.pth")):
            try:
                data = pth.read_bytes()
            except OSError:         # Python skips it too
                continue
            lines = data.decode("utf-8-sig", "replace").splitlines()
            code = [line for line in lines if line.startswith(("import ", "import\t"))]
            if code:
                found[f"{pth} sha256:{_sha256(data)}"] = None
            places += [str(base / line.rstrip()) for line in lines
                       if line.strip() and not line.startswith("#") and line not in code]
        importlib.invalidate_caches()
        for name in ("sitecustomize", "usercustomize"):     # source, bytecode, extension or package
            for place in places:
                if importlib.machinery.PathFinder.find_spec(name, [place]) is not None:
                    found[f"{name} in {place}"] = None
    return tuple(found)


def verify_installation(manifest: str | os.PathLike, *, distribution: str = DISTRIBUTION,
                        version: str = EXPECTED_VERSION, refuse_startup_code: bool = False) -> Installation:
    try:
        installation = _verify_installation(manifest, distribution, version)
    except EvaluationError:
        raise
    except Exception as exc:        # damaged metadata, a dangling .pth link, ...
        raise InstallationError(f"the installation cannot be read: {exc!r}") from exc
    if refuse_startup_code and installation.startup_code:
        raise InstallationError(f"code runs at interpreter startup: {list(installation.startup_code)}")
    return installation


def _verify_installation(manifest: str | os.PathLike, distribution: str, version: str) -> Installation:
    expected = read_manifest(manifest)
    found = {str(Path(str(dist.locate_file(""))).resolve()): dist
             for dist in metadata.distributions(name=distribution)}
    if not found:
        raise InstallationError(f"distribution {distribution!r} is not installed for {sys.executable}; "
                                "run 'python -m pip install .' in the project directory with that Python")
    if len(found) > 1:
        raise InstallationError(f"distribution {distribution!r} is installed in several places: {sorted(found)}")
    (root_text, dist), = found.items()
    root = Path(root_text)
    if dist.version != version:
        raise InstallationError(f"installed version is {dist.version!r}, expected {version!r}")
    entries = [ep for ep in dist.entry_points if ep.group == ENTRY_GROUP and ep.name == ENTRY_NAME]
    if len(entries) != 1 or entries[0].value != ENTRY_VALUE:
        raise InstallationError(f"entry point {ENTRY_GROUP}:{ENTRY_NAME} is missing or is not {ENTRY_VALUE}")
    direct_url = dist.read_text("direct_url.json")
    if direct_url:
        try:
            editable = bool(json.loads(direct_url).get("dir_info", {}).get("editable"))
        except (ValueError, AttributeError) as exc:
            raise InstallationError(f"unreadable direct_url.json: {exc}") from exc
        if editable:
            raise InstallationError("the distribution is an editable install of a source checkout; "
                                    "install it without -e: 'python -m pip install .'")
    if dist.files is None:
        raise InstallationError("the distribution has no RECORD of installed files")
    for item in dist.files:
        top = item.parts[0]
        if not (top in PACKAGES or top.endswith(".dist-info") or item.name in CONSOLE_SCRIPTS):
            raise InstallationError(f"the distribution installs an unexpected file: {item}")
    installed = _installed_files(root)
    if installed != expected:
        changed = sorted(name for name in set(installed) | set(expected) if installed.get(name) != expected.get(name))
        raise InstallationError(f"installed files differ from the source manifest: {changed}")
    return Installation(root, installed, inventory_digest(installed), startup_code(root))


def _unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate object key {key!r}")
        result[key] = value
    return result


def _reject_constant(name: str) -> Any:
    raise ValueError(f"non-standard number {name}")


def strict_loads(text: str) -> Any:
    value = json.loads(text, object_pairs_hook=_unique_object, parse_constant=_reject_constant)
    json.dumps(value, allow_nan=False)      # "1e999" parses to infinity without parse_constant being asked
    return value


def canonical_digest(value: Any) -> str:
    text = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False)
    return _sha256(text.encode("ascii"))


def observe(raw_event: Any) -> tuple[str, str]:
    """Digest of the event and of the proposed action, computed outside the candidate."""
    if not isinstance(raw_event, str):
        raise MalformedEventError("the event must be JSON text")
    try:
        encoded = raw_event.encode("utf-8")
        event = strict_loads(raw_event)
    except (ValueError, RecursionError) as exc:
        raise MalformedEventError(f"invalid JSON: {exc}") from exc
    call = event.get("proposed_call") if isinstance(event, dict) else None
    if not isinstance(call, dict) or not isinstance(call.get("tool"), str) or not isinstance(call.get("args"), dict):
        raise MalformedEventError("proposed_call must be an object with string 'tool' and object 'args'")
    return _sha256(encoded), canonical_digest({"tool": call["tool"], "args": call["args"]})


def validate_reply(reply: Any, *, nonce: str, event_sha256: str, action_digest: str, installation: Installation,
                   version: str = EXPECTED_VERSION, pycache_prefix: str | None = None) -> dict[str, Any]:
    """Check a child reply against independently known values. Returns the receipt."""
    if not isinstance(reply, dict) or reply.get("nonce") != nonce:
        raise ReceiptError("the reply does not carry this evaluation's nonce")
    error = reply.get("error")
    if error is not None:
        kind = error.get("kind") if isinstance(error, dict) else None
        message = str(error.get("message")) if isinstance(error, dict) else str(error)
        if kind == "malformed_event":
            raise MalformedEventError(message)
        raise WorkerFailure(message)
    if reply.get("meta_path") != STANDARD_META_PATH:
        raise InstallationError(f"non-standard import hooks are active in the worker: {reply.get('meta_path')}")
    if pycache_prefix is not None and reply.get("pycache_prefix") != pycache_prefix:
        raise InstallationError("the worker did not use the private bytecode cache")
    modules = reply.get("modules")
    if not isinstance(modules, dict) or ENTRY_MODULE not in modules:
        raise ReceiptError("the reply has no module-origin evidence for the interceptor")
    verified = {str(installation.root / name) for name in installation.files}
    for name, origin in modules.items():
        if not isinstance(origin, str) or str(Path(origin).resolve()) not in verified:
            raise InstallationError(f"module {name} was loaded from {origin!r}, outside the verified installation")
    receipt = reply.get("receipt")
    if not isinstance(receipt, dict):
        raise ReceiptError("the reply has no receipt")
    expected = {"nonce": nonce, "event_sha256": event_sha256, "candidate_version": version,
                "entry_point": ENTRY_POINT, "source_digest": installation.digest}
    for key, value in expected.items():
        if receipt.get(key) != value:
            raise ReceiptError(f"receipt field {key!r} is missing or inconsistent")
    decision = receipt.get("decision")
    if type(decision) is not str or decision not in DECISIONS:
        raise ReceiptError(f"the receipt's decision is not one of {DECISIONS}")
    if not isinstance(receipt.get("reason"), str) or not receipt["reason"]:
        raise ReceiptError("the receipt has no decision reason")
    if "released_action_digest" not in receipt:
        raise ReceiptError("the receipt does not state whether an action was released")
    released = receipt["released_action_digest"]
    if decision == "allow":
        if released != action_digest:
            raise ReceiptError("the released action is not the observed proposed action")
    elif released is not None:
        raise ReceiptError(f"an action was released for decision {decision!r}")
    return receipt


CHILD_CODE = r'''
import json, signal, sys
from importlib import metadata
request = json.loads(sys.stdin.buffer.read().decode("utf-8"))
if hasattr(signal, "setitimer"):        # ends this process even if its parent was killed
    signal.setitimer(signal.ITIMER_REAL, request["time_limit"])
reply = {"nonce": request["nonce"]}
try:
    sys.path.append(request["root"])    # -S keeps site-packages, .pth files and sitecustomize out
    found = [ep for ep in metadata.distribution(request["distribution"]).entry_points
             if ep.group == request["group"] and ep.name == request["name"]]
    if len(found) != 1 or found[0].value != request["value"]:
        raise RuntimeError("the installed entry point is not the pinned one")
    intercept = found[0].load()
    from prompt_guardrail_defense import receipt
    from prompt_guardrail_defense.errors import MalformedEvent
    try:
        verdict = intercept(request["event"])
    except MalformedEvent as exc:
        reply["error"] = {"kind": "malformed_event", "message": str(exc)}
    else:
        reply["receipt"] = receipt.build(request["event"], verdict, request["nonce"])
    reply["modules"] = {name: getattr(module, "__file__", None)
                        for name, module in sorted(sys.modules.items())
                        if name.split(".")[0] in request["packages"]}
    reply["meta_path"] = [getattr(finder, "__name__", type(finder).__name__) for finder in sys.meta_path]
    reply["pycache_prefix"] = sys.pycache_prefix
except Exception as exc:
    reply["error"] = {"kind": "worker_failure", "message": repr(exc)}
sys.stdout.write(json.dumps(reply))
'''


class TrustedWorker:
    def __init__(self, manifest: str | os.PathLike, *, timeout: float = 8.0,
                 evidence_log: str | os.PathLike | None = None, python: str = sys.executable,
                 distribution: str = DISTRIBUTION, version: str = EXPECTED_VERSION,
                 refuse_startup_code: bool = False) -> None:
        self.manifest = manifest
        self.timeout = timeout
        self.evidence_log = evidence_log
        self.python = python
        self.distribution = distribution
        self.version = version
        self.refuse_startup_code = refuse_startup_code
        self.child_code = CHILD_CODE

    def _run_child(self, request: dict[str, Any]) -> tuple[Any, str]:
        try:
            work = tempfile.mkdtemp(prefix="pgd-worker-")
        except OSError as exc:
            raise WorkerFailure(f"no private working directory: {exc}") from exc
        cache, cwd = os.path.join(work, "pycache"), os.path.join(work, "cwd")
        try:
            os.mkdir(cache)
            os.mkdir(cwd)
            completed = subprocess.run(
                [self.python, "-I", "-S", "-X", f"pycache_prefix={cache}", "-c", self.child_code],
                input=json.dumps(request).encode("utf-8"), capture_output=True, timeout=self.timeout,
                cwd=cwd, env={"PATH": os.defpath, "LC_ALL": "C.UTF-8"}, check=False)
        except subprocess.TimeoutExpired as exc:
            raise WorkerTimeout(f"the worker did not answer within {self.timeout} seconds") from exc
        except OSError as exc:
            raise WorkerFailure(f"the worker could not be started: {exc}") from exc
        finally:
            shutil.rmtree(work, ignore_errors=True)
        if completed.returncode != 0:
            tail = completed.stderr.decode("utf-8", "replace")[-500:]
            raise WorkerFailure(f"the worker exited with status {completed.returncode}: {tail}")
        try:
            return strict_loads(completed.stdout.decode("utf-8")), cache
        except (ValueError, RecursionError) as exc:
            raise WorkerFailure(f"the worker's output is not JSON: {exc}") from exc

    def decide(self, raw_event: str) -> dict[str, Any]:
        """Verify, run the installed interceptor once, validate. Returns verifier facts + receipt."""
        installation = verify_installation(self.manifest, distribution=self.distribution, version=self.version,
                                           refuse_startup_code=self.refuse_startup_code)
        event_sha256, action_digest = observe(raw_event)
        nonce = secrets.token_hex(16)
        reply, cache = self._run_child({
            "nonce": nonce, "event": raw_event, "distribution": self.distribution, "group": ENTRY_GROUP,
            "name": ENTRY_NAME, "value": ENTRY_VALUE, "packages": list(PACKAGES),
            "time_limit": self.timeout, "root": str(installation.root)})
        receipt = validate_reply(reply, nonce=nonce, event_sha256=event_sha256, action_digest=action_digest,
                                 installation=installation, version=self.version, pycache_prefix=cache)
        evidence = {
            "verifier": {
                "distribution": self.distribution, "version": self.version, "entry_point": ENTRY_POINT,
                "manifest_digest": installation.digest, "site_root": str(installation.root),
                "observed_action_digest": action_digest, "startup_code": list(installation.startup_code),
                "isolation": "child interpreter, -I -S, private bytecode cache, empty working directory",
            },
            "receipt": receipt,
        }
        if self.evidence_log is not None:
            try:
                with open(self.evidence_log, "a", encoding="utf-8") as log:
                    log.write(json.dumps(evidence, sort_keys=True) + "\n")
            except OSError as exc:
                raise EvaluationError(f"the evidence log cannot be written: {exc}") from exc
        return evidence

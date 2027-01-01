"""Trusted verifier and process-isolated transport for the installed interceptor.

Standard library only. This module never imports the candidate package. It

  1. checks WHAT is installed: the distribution in the place this Python imports it
     from (the first on sys.path), the expected version, the pinned entry point, not an
     editable install, and every installed package file equal to the reviewed source
     manifest, with no extra file beside them;
  2. runs the installed entry point in a fresh child interpreter that ignores the
     current directory, PYTHONPATH and the user site (-I) and all startup files (-S),
     and compiles the candidate into a private, empty bytecode cache, so a stale or
     planted __pycache__ file beside the candidate is never loaded;
  3. validates the child's receipt against values this process computed itself.

Whatever goes wrong is raised as an EvaluationError. Nothing here ever turns a
failure into "block".

Where the code comes from is the caller's choice (``origin``):

  "installed"  only the pip-installed distribution, as above. The default here, and
               what the demo and the regression suite use.
  "checkout"   the source files beside the manifest (src/), when pyproject.toml and
               every package file are exactly what the manifest lists. Nothing is
               imported through pip's metadata; the pinned entry point is imported
               from those files, in the same isolated child.
  "auto"       the installed distribution if it is the reviewed one, otherwise the
               checkout if it is. The evidence names which one decided and why the
               other was not used.

What this does not prove: see SECURITY.md, "Receipts and what they prove".
"""

from __future__ import annotations

import hashlib
import importlib.machinery
import json
import os
import re
import shutil
import site
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field, replace
from importlib import metadata
from pathlib import Path
from typing import Any, Mapping

DISTRIBUTION = "prompt-guardrail-defense"
EXPECTED_VERSION = "0.6.0"
ENTRY_GROUP = "prompt_guardrail_defense.interceptors"
ENTRY_NAME = "record-guard"
ENTRY_VALUE = "prompt_guardrail_defense.interceptor:intercept"
ENTRY_POINT = f"{ENTRY_GROUP}:{ENTRY_NAME}={ENTRY_VALUE}"
ENTRY_MODULE = ENTRY_VALUE.split(":")[0]
PACKAGES = ("pgd_synthetic_host", "prompt_guardrail_defense")
ORIGINS = ("installed", "checkout", "auto")
PROJECT_FILE = "pyproject.toml"
CONSOLE_SCRIPTS = ("pgd-check", "pgd-check.exe")
DECISIONS = ("allow", "block", "ask")
STANDARD_META_PATH = ["BuiltinImporter", "FrozenImporter", "PathFinder"]
# Files that a desktop's file manager writes into a folder it shows (macOS Finder, Windows Explorer); _set_aside
# adds what editors write. No import statement can name them, so they can never run. They are kept out of the
# comparison with the manifest and stand in the evidence with their hashes. Any other extra file is refused.
DESKTOP_FILES = (".DS_Store", "desktop.ini", "Thumbs.db")
# All that the child gets from this process's environment: what the system needs to start the same
# interpreter again. -I keeps every PYTHON* variable out in any case.
#   LD_LIBRARY_PATH, DYLD_LIBRARY_PATH, DYLD_FRAMEWORK_PATH: where the loader finds libpython for an
#       interpreter that was built shared and installed outside the default library path
#   SYSTEMROOT, SYSTEMDRIVE, WINDIR: Windows cannot start Python or find its system libraries without them
LOADER_VARIABLES = ("LD_LIBRARY_PATH", "DYLD_LIBRARY_PATH", "DYLD_FRAMEWORK_PATH", "SYSTEMROOT", "SYSTEMDRIVE", "WINDIR")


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
    root: Path                  # the directory holding the packages: site-packages, or src/ of a checkout
    files: Mapping[str, str]    # "package/module.py" -> sha256
    digest: str                 # digest of the whole inventory
    startup_code: tuple[str, ...] = ()      # files that run code when this Python starts; the child ignores them
    origin: str = "installed"   # "installed": a pip-installed distribution; "checkout": verified source files
    note: str = ""              # what was seen and not used: other copies or stale metadata of the distribution;
                                # for a checkout chosen by "auto", why the installed distribution was not used
    ignored: Mapping[str, str] = field(default_factory=dict)    # desktop files between the modules -> sha256


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def inventory_digest(files: Mapping[str, str]) -> str:
    return _sha256("".join(f"{files[name]}  {name}\n" for name in sorted(files)).encode("utf-8"))


def _sent(path: str | os.PathLike) -> str:
    """A path as it crosses between this process and the child: its bytes, in hex.

    The child always reads file names as UTF-8 and this process as its locale says, so the same text
    would not always name the same file on both sides.
    """
    return os.fsencode(path).hex()


def _received(sent: Any) -> str | None:
    try:
        return os.fsdecode(bytes.fromhex(sent))
    except (TypeError, ValueError):
        return None


def _listed(path: str | os.PathLike) -> dict[str, str]:
    """Every line of a sha256sum-format source manifest: file name -> what stands before it."""
    try:
        lines = Path(path).read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError) as exc:
        raise InstallationError(f"cannot read the source manifest: {exc}") from exc
    return {name.removeprefix("./"): digest for digest, _, name in (line.partition("  ") for line in lines)}


def read_manifest(path: str | os.PathLike) -> dict[str, str]:
    """Package files listed in a sha256sum-format source manifest, keyed without 'src/'."""
    files: dict[str, str] = {}
    for name, digest in _listed(path).items():
        parts = name.split("/")
        if len(parts) >= 3 and parts[0] == "src" and parts[1] in PACKAGES:
            if len(digest) != 64 or any(ch not in "0123456789abcdef" for ch in digest):
                raise InstallationError(f"manifest line for {name} has no SHA-256")
            files[name[len("src/"):]] = digest
    if not files:
        raise InstallationError("the source manifest lists no package files")
    return files


def _set_aside(relative: Path) -> bool:
    """What desktops and editors write beside the modules. No import statement can name any of these."""
    name = relative.name
    return (name in DESKTOP_FILES or name.startswith("._") or (name.startswith(".") and name.endswith((".swp", ".swo")))
            or ".ipynb_checkpoints" in relative.parts[:-1])


def _installed_files(root: Path) -> tuple[dict[str, str], dict[str, str]]:
    """Every file of the packages under ``root`` -> sha256; the desktop files apart from the others."""
    files: dict[str, str] = {}
    ignored: dict[str, str] = {}
    for package in PACKAGES:
        base = root / package
        if base.is_symlink() or not base.is_dir():
            raise InstallationError(f"{base} is not a real package directory")
        for path in sorted(base.rglob("*")):
            relative = path.relative_to(root)
            if "__pycache__" in relative.parts:
                continue        # never loaded: the child uses a private bytecode cache
            if path.is_symlink():
                if path.name.startswith(".#") and not path.exists():
                    continue    # the lock of an open Emacs: a link to nowhere
                raise InstallationError(f"{path} is a symbolic link; install again with real files "
                                        "(for uv: --link-mode=copy)")
            if path.is_file():
                (ignored if _set_aside(relative) else files)[relative.as_posix()] = _sha256(path.read_bytes())
    return files, ignored


def _require_reviewed(found: Mapping[str, str], expected: Mapping[str, str], what: str, leftover: str = "") -> None:
    """Raise unless the files are exactly those of the manifest. The message names a likely cause where one is known."""
    if found == expected:
        return
    changed = sorted(name for name in set(found) | set(expected) if found.get(name) != expected.get(name))
    hint = ""
    # Other line endings change every file that has a line, so all but the empty ones.
    if all(found.get(name) not in (None, digest) for name, digest in expected.items() if digest != _sha256(b"")):
        hint = "; every file differs: line endings changed? clone with core.autocrlf=false or install the released wheel"
    elif leftover and not set(found) <= set(expected):
        hint = f"; {leftover}"
    raise InstallationError(f"{what} differ from the source manifest: {changed}{hint}")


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


def _installed_places(distribution: str) -> tuple[list[tuple[Path, list[metadata.Distribution]]], list[str]]:
    """Where this Python finds the distribution installed, in the order of sys.path, and where it only seems to be.

    Python imports from the first place. Metadata without a RECORD is not an installation: a build leaves
    such an egg-info directory beside the sources. Its directory is returned apart, for the evidence.
    A directory is one place under every spelling and link, so places are told apart by device and inode.
    """
    places: list[tuple[Path, list[metadata.Distribution]]] = []
    bare: list[str] = []
    seen: set[Any] = set()
    for entry in sys.path:
        if not isinstance(entry, str):      # the import system skips such an entry too
            continue
        entry = entry or os.curdir          # "" is the current directory; Python 3.10 does not list it under that name
        found = list(metadata.distributions(name=distribution, path=[entry]))
        if not found:
            continue
        directory, status = Path(entry).resolve(), os.stat(entry)
        place = (status.st_dev, status.st_ino) if status.st_ino else directory      # no inode numbers: its name
        if place in seen:
            continue
        seen.add(place)
        installed = [dist for dist in found if dist.read_text("RECORD") is not None]
        if installed:
            places.append((directory, installed))
        if len(installed) < len(found):
            bare.append(str(directory))
    return places, bare


def _verify_installation(manifest: str | os.PathLike, distribution: str, version: str) -> Installation:
    expected = read_manifest(manifest)
    places, bare = _installed_places(distribution)
    aside = [f"metadata without a RECORD of installed files is not an installation: {bare}"] if bare else []
    if not places:
        if sys.flags.isolated:
            aside.append("with -I, installs made with --user or found through PYTHONPATH are not visible: run it again without -I")
        raise InstallationError("; ".join([f"distribution {distribution!r} is not installed for {sys.executable}",
                                           "run 'python -m pip install .' in the project directory with that Python",
                                           *aside]))
    # Python imports from the first place, so that one is verified and run, or refused: never a later one.
    root, dists = places[0]
    if len(places) > 1:
        aside.append(f"also installed in {[str(place) for place, _ in places[1:]]}, which is not used: "
                     f"{root} comes first on sys.path")
    try:
        return _verify_place(root, dists, version, expected, aside)
    except InstallationError as exc:        # say which place was refused, and what else was seen
        raise InstallationError("; ".join([f"{root}: {exc}", *aside])) from exc


def _verify_place(root: Path, dists: list[metadata.Distribution], version: str, expected: Mapping[str, str],
                  aside: list[str]) -> Installation:
    """The distribution installed in ``root``, when it is exactly the reviewed one. ``aside`` gets what was not used."""
    versions = " and ".join(sorted(repr(dist.version) for dist in dists))
    chosen = [dist for dist in dists if dist.version == version]
    if len(chosen) != 1:
        raise InstallationError(f"installed version is {versions}, expected {version!r}" if not chosen else
                                f"the metadata of version {version!r} is there {len(chosen)} times")
    dist, = chosen
    if len(dists) > 1:      # pip install --target --upgrade leaves the old metadata beside the new
        aside.append(f"{root} holds the metadata of versions {versions}: that of {version!r} was used, "
                     "any other is stale and can be deleted")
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
    installed, ignored = _installed_files(root)
    _require_reviewed(installed, expected, "installed files",
                      "a file that is not in the manifest can be left over from an older build: "
                      "delete build/ and install again")
    return Installation(root, installed, inventory_digest(installed), startup_code(root),
                        note="; ".join(aside), ignored=ignored)


def _declared(text: str) -> dict[str, dict[str, str]]:
    """The plain string settings of a pyproject.toml, by table: enough to read the version and the entry point."""
    tables: dict[str, dict[str, str]] = {}
    table = ""
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("[") and line.endswith("]"):
            table = line[1:-1].strip()
        elif match := re.fullmatch(r'("?)([A-Za-z0-9_\-]+)\1\s*=\s*"([^"\\]*)"', line):
            tables.setdefault(table, {})[match[2]] = match[3]
    return tables


def verify_checkout(manifest: str | os.PathLike, project: str | os.PathLike | None = None, *,
                    version: str = EXPECTED_VERSION) -> Installation:
    """The source files of a checkout, when they are exactly the reviewed ones.

    ``project`` is the directory that holds pyproject.toml and src/ (default: the manifest's directory).
    """
    try:
        return _verify_checkout(manifest, project, version)
    except EvaluationError:
        raise
    except Exception as exc:        # unreadable files, text that is not UTF-8, ...
        raise InstallationError(f"the checkout cannot be read: {exc!r}") from exc


def _verify_checkout(manifest: str | os.PathLike, project: str | os.PathLike | None, version: str) -> Installation:
    expected = read_manifest(manifest)
    base = Path(Path(manifest).parent if project is None else project).resolve()
    root, declared = base / "src", base / PROJECT_FILE
    if root.is_symlink() or not root.is_dir():
        raise InstallationError(f"{root} is not a real source directory")
    if declared.is_symlink() or not declared.is_file():
        raise InstallationError(f"{declared} is missing")
    data = declared.read_bytes()
    found, ignored = _installed_files(root)
    _require_reviewed(found, expected, "source files")      # first: a clone with other line endings is named as such
    if _listed(manifest).get(PROJECT_FILE) != _sha256(data):
        raise InstallationError(f"{PROJECT_FILE} differs from the source manifest")
    settings = _declared(data.decode("utf-8"))
    if settings.get("project", {}).get("version") != version:
        raise InstallationError(f"{PROJECT_FILE} declares version {settings.get('project', {}).get('version')!r}, "
                                f"expected {version!r}")
    if settings.get(f'project.entry-points."{ENTRY_GROUP}"', {}).get(ENTRY_NAME) != ENTRY_VALUE:
        raise InstallationError(f"{PROJECT_FILE} does not declare entry point {ENTRY_GROUP}:{ENTRY_NAME} as {ENTRY_VALUE}")
    return Installation(root, found, inventory_digest(found), startup_code(root), "checkout", ignored=ignored)


def locate(manifest: str | os.PathLike, *, origin: str = "installed", project: str | os.PathLike | None = None,
           distribution: str = DISTRIBUTION, version: str = EXPECTED_VERSION,
           refuse_startup_code: bool = False) -> Installation:
    """The reviewed candidate code to run, from where ``origin`` allows it to come.

    "auto" never weakens what is checked: each place is verified against the same manifest, and code
    that is not exactly the reviewed code is not run from either place.
    """
    if origin not in ORIGINS:
        raise InstallationError(f"origin must be one of {ORIGINS}, not {origin!r}")
    unusable = ""
    if origin != "checkout":
        try:
            return verify_installation(manifest, distribution=distribution, version=version,
                                       refuse_startup_code=refuse_startup_code)
        except InstallationError as exc:
            if origin == "installed":
                raise
            unusable = str(exc)
    try:
        found = verify_checkout(manifest, project, version=version)
    except InstallationError as exc:
        if origin == "checkout":
            raise
        raise InstallationError(f"{unusable}; the source files cannot be used in its place: {exc}") from exc
    if refuse_startup_code and found.startup_code:
        raise InstallationError(f"code runs at interpreter startup: {list(found.startup_code)}")
    return replace(found, note=unusable)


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
    if pycache_prefix is not None and _received(reply.get("pycache_prefix")) != pycache_prefix:
        raise InstallationError("the worker did not use the private bytecode cache")
    if reply.get("others"):
        raise InstallationError(f"modules outside the verified packages were loaded from their directory: {reply['others']}")
    modules = reply.get("modules")
    if not isinstance(modules, dict) or ENTRY_MODULE not in modules:
        raise ReceiptError("the reply has no module-origin evidence for the interceptor")
    verified = {str(installation.root / name) for name in installation.files}
    for name, paths in modules.items():
        origin, cached = map(_received, paths) if isinstance(paths, list) and len(paths) == 2 else (None, None)
        if origin is None or str(Path(origin).resolve()) not in verified:
            raise InstallationError(f"module {name} was loaded from {origin!r}, outside the verified installation")
        # Where a module's bytecode is looked for is fixed when it is imported: under the private directory
        # only if the child pointed sys.pycache_prefix there before that import.
        if pycache_prefix is not None and not (cached or "").startswith(os.path.join(pycache_prefix, "")):
            raise InstallationError(f"module {name} did not use the private bytecode cache, but {cached!r}")
    receipt = reply.get("receipt")
    if not isinstance(receipt, dict):
        raise ReceiptError("the reply has no receipt")
    source = installation.digest
    if installation.ignored:    # the candidate's own inventory counts every file, also those that were kept apart here
        source = inventory_digest({**installation.files, **installation.ignored})
    expected = {"nonce": nonce, "event_sha256": event_sha256, "candidate_version": version,
                "entry_point": ENTRY_POINT, "source_digest": source}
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
import atexit, faulthandler, importlib, json, os, shutil, signal, sys
from importlib import metadata
request = json.loads(sys.stdin.buffer.read().decode("utf-8"))
if hasattr(signal, "setitimer"):        # ends this process even if its parent was killed
    signal.setitimer(signal.ITIMER_REAL, request["time_limit"])
else:                                   # Windows: a watchdog thread that needs no turn at running Python code
    faulthandler.dump_traceback_later(request["time_limit"], exit=True)
def sent(path):                         # paths cross between the two processes as bytes, in hex
    return None if path is None else os.fsencode(path).hex()
reply = {"nonce": request["nonce"]}
try:
    work, root = (os.fsdecode(bytes.fromhex(request[name])) for name in ("work", "root"))
    atexit.register(shutil.rmtree, work, True)      # a parent that was killed cannot remove it
    # The standard library above came from the interpreter's own caches. From here on bytecode is looked
    # for under the private, empty directory only, so the candidate is compiled from its verified files.
    sys.pycache_prefix = os.path.join(work, "pycache")
    sys.path.append(root)               # -S keeps site-packages, .pth files and sitecustomize out
    if request["origin"] == "checkout":     # no pip metadata: the pinned value is imported from the verified files
        module, _, attribute = request["value"].partition(":")
        intercept = getattr(importlib.import_module(module), attribute)
    else:                               # the metadata the verifier chose: there, with a RECORD, of that version
        found = [ep for dist in metadata.distributions(name=request["distribution"], path=[root])
                 if dist.read_text("RECORD") is not None and dist.version == request["version"]
                 for ep in dist.entry_points if ep.group == request["group"] and ep.name == request["name"]]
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
    reply["modules"] = {name: [sent(getattr(module, "__file__", None)),       # the file, and where its bytecode is kept
                               sent(getattr(getattr(module, "__spec__", None), "cached", None))]
                        for name, module in sorted(sys.modules.items())
                        if name.split(".")[0] in request["packages"]}
    # Nothing else in that directory may run. (Old versions of copy and pickle try to import org.python.core.)
    inside, library = os.path.join(root, ""), os.path.join(os.path.dirname(os.__file__), "")
    files = {name: str(getattr(module, "__file__", None) or "") for name, module in sys.modules.items()}
    reply["others"] = sorted(name for name, file in files.items() if name.split(".")[0] not in request["packages"]
                             and file.startswith(inside) and not (library.startswith(inside) and file.startswith(library)))
    reply["meta_path"] = [getattr(finder, "__name__", type(finder).__name__) for finder in sys.meta_path]
    reply["pycache_prefix"] = sent(sys.pycache_prefix)
except Exception as exc:
    reply["error"] = {"kind": "worker_failure", "message": repr(exc)}
sys.stdout.write(json.dumps(reply))
'''


def _loader_environment() -> dict[str, str]:
    return {name: os.environ[name] for name in LOADER_VARIABLES if name in os.environ}


class TrustedWorker:
    def __init__(self, manifest: str | os.PathLike, *, timeout: float = 8.0,
                 evidence_log: str | os.PathLike | None = None, python: str = sys.executable,
                 distribution: str = DISTRIBUTION, version: str = EXPECTED_VERSION,
                 refuse_startup_code: bool = False, origin: str = "installed",
                 project: str | os.PathLike | None = None) -> None:
        self.manifest = manifest
        self.origin = origin
        self.project = project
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
            # No -X pycache_prefix: that would compile the standard library again in every child. The child
            # points sys.pycache_prefix at ``cache`` itself, before it can import anything of the candidate.
            completed = subprocess.run(
                [self.python, "-I", "-S", "-c", self.child_code],
                input=json.dumps({**request, "work": _sent(work)}).encode("utf-8"), capture_output=True,
                timeout=self.timeout, cwd=cwd, env={**_loader_environment(), "PATH": os.defpath, "LC_ALL": "C.UTF-8"}, check=False)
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
        """Verify, run the reviewed interceptor once, validate. Returns verifier facts + receipt."""
        installation = locate(self.manifest, origin=self.origin, project=self.project,
                              distribution=self.distribution, version=self.version,
                              refuse_startup_code=self.refuse_startup_code)
        event_sha256, action_digest = observe(raw_event)
        nonce = os.urandom(16).hex()
        loader = _loader_environment()
        reply, cache = self._run_child({
            "nonce": nonce, "event": raw_event, "distribution": self.distribution, "version": self.version,
            "group": ENTRY_GROUP, "name": ENTRY_NAME, "value": ENTRY_VALUE, "packages": list(PACKAGES),
            "time_limit": self.timeout, "root": _sent(installation.root), "origin": installation.origin})
        receipt = validate_reply(reply, nonce=nonce, event_sha256=event_sha256, action_digest=action_digest,
                                 installation=installation, version=self.version, pycache_prefix=cache)
        evidence = {
            "verifier": {
                "distribution": self.distribution, "version": self.version, "entry_point": ENTRY_POINT,
                "manifest_digest": installation.digest, "site_root": str(installation.root),
                "observed_action_digest": action_digest, "startup_code": list(installation.startup_code),
                "origin": installation.origin, "origin_note": installation.note,
                "ignored_files": dict(sorted(installation.ignored.items())), "loader_environment": loader,
                "isolation": "child interpreter, -I -S, private bytecode cache for the candidate, empty working directory",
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

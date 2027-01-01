# Dependency inventory

## Runtime (installed package)

| Dependency | Version | Source | Purpose |
|---|---|---|---|
| Python | 3.10 or later | the system | interpreter |
| Python standard library | same | the system | `json`, `re`, `hashlib`, `dataclasses`, `typing`, `collections.abc`, `pathlib`, `argparse`, `secrets`, `threading`, `time`, `sys`, `bisect`, `decimal`, `functools`, `itertools`, `textwrap`, `unicodedata` |

Third-party runtime dependencies: **none** (`dependencies = []` in `pyproject.toml`).
`tests/test_organizer.py::InstallationTests::test_core_imports_nothing_outside_the_standard_library`
checks the installed source for this (passes).

## Verifier, demo, tests (not installed)

| Dependency | Used by | Purpose |
|---|---|---|
| Python standard library | `harness/`, `demo/`, `tests/`, `benchmark/` | additionally `importlib.metadata`, `importlib.util`, `importlib.machinery`, `py_compile`, `subprocess`, `tempfile`, `shutil`, `site`, `os`, `unittest`, `ast`, `atexit`, `contextlib`, `io`, `marshal`, `signal`, `tokenize` |

No test framework beyond `unittest` is needed.

## Build time

| Dependency | Version | Needed for |
|---|---|---|
| setuptools | 68 or later | build backend named in `pyproject.toml` |
| wheel | any recent | only if setuptools is older than 70.1 |
| pip | any that supports `--no-build-isolation` | building and installing the wheel |

These are not downloaded by the validation plan. They must already be present on
the guest image. Record their versions during validation.

## Organizer software (not included)

| Item | Commit used | Use |
|---|---|---|
| `eval-harness-core` | `62fd53f7db46817c6eb9f9e4e158f6dcc676ee51` (tag `v0.2.0`) | installed into the run environment to score the scoped cases |
| `eval-prompt-injection` | `a4ef49c209453980bb44d1b1a3900d9d8008ca48` | same |

Both were cloned from GitHub on 2026-12-31. Their licence line was changed in a scratch
copy so that the older setuptools could build them; the installed Python files are
identical to the clones.

No code from these repositories is copied into this project. The scoped case files under
`benchmark/scoped/` contain their public cases, with their licence beside them.

## Versions used in the recorded runs

| Item | Second to fifth run |
|---|---|
| System | Ubuntu 24.04 container |
| Python | 3.12.3, the distribution's own; in the fifth run the suite, the demo and the harness also with 3.10.20, 3.11.18 and 3.13.18 |
| pip / setuptools / wheel | 24.0 / 68.1.2 / 0.42.0 |
| Wheel SHA-256, second run (version 0.2.0) | `29edc1ba6420b2e3d3ffb6c627868e34e64d62a922b6c6a48f2fef9a72f76051` |
| Wheel SHA-256, fourth run (version 0.5.0) | `790c37c3da2639753b5dd517741e52211d4392182143de941856666bcf3b5c11` |
| Wheel SHA-256, fifth run (version 0.6.0) | `915c1b56cec7cfb81c834c1f923af31c3b691103395156b992ea4f2e934e55d2` |

A wheel built again from the same files has the same contents and other time stamps, and so another
SHA-256: the values above identify the wheels of the recorded runs, they cannot be reproduced.

The first run used the same tools. Python 3.13 on the same machine could not be used: it
could not build the package with this setuptools. With a wheel already built, or with a newer
setuptools, 3.13 works too (`results/fourth-run/environments.txt`). Python 3.10.20 is a
standalone build that was downloaded for the test (`results/fifth-run/python-versions.txt`).

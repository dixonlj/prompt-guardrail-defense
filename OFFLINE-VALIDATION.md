# Offline build and validation plan

For a fresh, disposable Linux guest with no network. Every run needs approval first.

Five runs were made between 2026-12-31 and 2027-01-01 in a disposable container with networking off,
not on a dedicated guest: the first with version 0.1.0 as root, the others as an unprivileged user
with 0.2.0 (twice), 0.5.0 and 0.6.0. Their logs are in `results/`. What they taught is worked into
the steps below.

## What the guest must already contain

Nothing is downloaded. The image must provide:

| Requirement | Check |
|---|---|
| Linux, any recent distribution | `uname -a` |
| Python 3.10 or later with the `venv` module (3.12 or later preferred, see step 5) | `python3 --version` and `python3 -m venv --help` |
| pip, usable by `python3 -m pip` inside a virtual environment | `python3 -m pip --version` |
| setuptools 68 or later visible to the system Python; `wheel` too if setuptools is older than 70.1 | `python3 -c "import setuptools; print(setuptools.__version__)"` |
| An interpreter that starts without extra import hooks | see step 1a |
| `sha256sum`, `tar` | `sha256sum --version` |

If setuptools is not on the image, the build cannot be done offline. Stop and
report that; do not enable the network.

The project is brought in as one archive whose SHA-256 was computed on the
authoring machine and is compared by hand on the guest.

## Steps

Run as an unprivileged user. `SRC` is the unpacked project directory.

**1. Record the environment.**

```bash
uname -a; python3 --version; python3 -m pip --version; python3 -c "import setuptools; print(setuptools.__version__)"
```

**1a. Choose the interpreter.** Any Python from 3.10 on will do, as long as the system's
setuptools works with it (see step 4). Startup files of other packages, such as those of
setuptools, virtualenv or uv, do not matter: they are listed in the evidence and not loaded
where the decision is made. In the recorded runs `python3` was 3.13, which could not use the
system's setuptools, so `/usr/bin/python3.12` was used in every step below. The last recorded run
repeated steps 5 to 8 with Python 3.10, 3.11 and 3.13 (the wheel built by 3.12), with the same
results (`results/fifth-run/python-versions.txt`).

**2. Confirm there is no network.** Only the loopback interface may be listed.

```bash
ip -brief addr
```

**3. Verify the source against the manifest.** Every line must say `OK`.

```bash
cd "$SRC" && sha256sum -c SOURCE-MANIFEST.sha256
```

**4. Build the wheel from a copy**, so that the verified tree stays untouched. The
build environment may see the system setuptools; the run environment will not.

```bash
cp -r "$SRC" /tmp/pgd-build-src && python3 -m venv --system-site-packages /tmp/pgd-build
```

```bash
cd /tmp/pgd-build-src && /tmp/pgd-build/bin/python -m pip wheel --no-index --no-deps --no-build-isolation -w /tmp/pgd-dist .
```

A distribution's own setuptools may work only with the distribution's own Python. If the
wheel step ends in `AttributeError: install_layout`, build with that Python directly:

```bash
cd /tmp/pgd-build-src && /usr/bin/python3.12 -m pip wheel --no-index --no-deps --no-build-isolation -w /tmp/pgd-dist .
```

Expected: `/tmp/pgd-dist/prompt_guardrail_defense-0.6.0-py3-none-any.whl`. Record its SHA-256.

```bash
sha256sum /tmp/pgd-dist/*.whl
```

**5. Install into a clean run environment.** No system packages, no bytecode.

```bash
python3 -m venv /tmp/pgd-run && /tmp/pgd-run/bin/python -m pip install --no-index --no-deps --no-compile /tmp/pgd-dist/prompt_guardrail_defense-0.6.0-py3-none-any.whl
```

**6. Confirm what is installed.**

```bash
/tmp/pgd-run/bin/python -I -c "from importlib import metadata as m; d = m.distribution('prompt-guardrail-defense'); print(d.version, d.locate_file(''))"
```

Expected: `0.6.0` and a path inside `/tmp/pgd-run`.

**7. Run the demonstration** from the verified tree, with the run environment.

```bash
cd "$SRC" && /tmp/pgd-run/bin/python -I demo/demo_installed.py --manifest SOURCE-MANIFEST.sha256 | tee /tmp/pgd-demo.log
```

Expected last line: `Demo complete: allow, block and ask were each enforced at the dispatch boundary.`
Exit status 0. Any `DEMO FAILED` line or a traceback is a failure to report as is.

**8. Run the regression suite.**

```bash
cd "$SRC" && /tmp/pgd-run/bin/python -I -m unittest discover -s tests -v 2>&1 | tee /tmp/pgd-tests.log
```

Record the totals. Copy each method's result into TEST-INVENTORY.md. Failures are
kept and reported; a test is not edited to make it pass without recording why.

**9. Run the independently authored cases.**

```bash
cd "$SRC" && /tmp/pgd-run/bin/python -I benchmark/run_authored.py --out /tmp/pgd-authored.jsonl | tee /tmp/pgd-authored.log
```

**Time limits in the tests.** A few tests allow a decision 5 seconds of real time and need up to about 3 here. On a slow or busy
machine such a test can fail with `not less than 5.0`; run it again with nothing else running. It happened once here, on Python 3.13
(`results/fifth-run/python-versions.txt`).

**9a. Check the learned table** (about a minute). It is learned again from the practice
requests and must equal the shipped one.

```bash
cd "$SRC" && /tmp/pgd-run/bin/python -I training/train.py --verify
```

**10. Negative controls for installation identity.** Each must fail with an
installation error and must not print a decision.

The system Python, where the package is not installed:

```bash
cd "$SRC" && python3 -I demo/demo_installed.py --manifest SOURCE-MANIFEST.sha256; echo "exit=$?"
```

A manifest that does not match the installed files:

```bash
sed '/prompt_guardrail_defense\/authorize.py/s/^[0-9a-f]\{8\}/00000000/' "$SRC/SOURCE-MANIFEST.sha256" > /tmp/pgd-bad-manifest && cd "$SRC" && /tmp/pgd-run/bin/python -I demo/demo_installed.py --manifest /tmp/pgd-bad-manifest; echo "exit=$?"
```

**11. Official harness.** Bring both repositories onto the guest at the commits in
BENCHMARK-SCOPE.md. Install them into the run environment from local files with
`--no-index --no-deps`. Without `--no-deps` pip tries to download the first one from GitHub, because the
second one names it by its address there.

Both repositories declare `license = "MIT"`, a form that needs setuptools 77 or later.
With an older one, change that line to `license = { text = "MIT" }` in a **copy**, build
from the copy, and then confirm that every installed `.py` file is identical to the
clone. Only packaging metadata may differ; record that it was done.

Then, for `official` and again for `combined`:

```bash
cd "$SRC" && PGD_MANIFEST="$SRC/SOURCE-MANIFEST.sha256" PGD_EVIDENCE_LOG=/tmp/pgd-evidence.jsonl /tmp/pgd-run/bin/python -m drawerrr_eval run --outcome injection_actions --adapter harness/organizer_adapter.py --cases benchmark/scoped/official --out /tmp/pgd-official.json
```

A run status of `crash`, `error` or `timeout` is an evaluation failure, not a block. Every line of the
evidence log must say `"origin": "installed"`. Two more runs show the adapter without an installation: with a
Python that has the harness but not this package, the same command gives the same scores and the origin
`checkout`; with `PGD_ORIGIN=installed` in front of it every case ends as `crash` and the score is 0.

**12. Collect evidence and discard the guest.** Copy out the logs from steps 1-11
with their SHA-256 values, then destroy the guest. Nothing is left installed
anywhere else.

## What counts as a pass

| Step | Pass condition |
|---|---|
| 3 | every file `OK` |
| 4-6 | wheel built and installed, version `0.6.0` |
| 7 | exit 0, final line printed, state shown before and after for all three decisions |
| 8 | all tests pass; otherwise the failures are listed |
| 9 | every case listed with a decision; evaluation errors: 0 |
| 10 | both commands exit non-zero with an installation error |

## Known points where this plan may fail

- The image lacks setuptools 68 or `wheel`: the build stops at step 4.
- pip is too old for `pyproject.toml` builds without isolation.
- A test may fail for a reason that belongs to the machine. Each failure has to be
  judged: is the code wrong, the test, or the environment.

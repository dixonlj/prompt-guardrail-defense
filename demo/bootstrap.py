"""One-command offline launcher for the packaged local demonstration."""
import argparse
import hashlib
import hmac
import subprocess
import sys
import tempfile
import venv
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WHEEL = ROOT / "wheels" / "prompt_guardrail_defense-0.3.1-py3-none-any.whl"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify", action="store_true", help="Verify, print proof, and exit.")
    parser.add_argument("--port", type=int, default=8765)
    opts = parser.parse_args()
    if not WHEEL.is_file():
        parser.error("The wheel is missing. Use the packaged bundle or build it into wheels/ as documented.")
    manifest=ROOT / "evidence" / "wheel-sha256.txt"
    try:
        expected, name = manifest.read_text(encoding="utf-8").split()
        actual=hashlib.sha256(WHEEL.read_bytes()).hexdigest()
        if name!=WHEEL.name or not hmac.compare_digest(actual,expected):
            raise ValueError("Wheel digest does not match")
    except (OSError,ValueError):
        parser.error("Bundled wheel failed its SHA-256 consistency check. Obtain a fresh bundle.")
    with tempfile.TemporaryDirectory(prefix="prompt-guardrail-demo-") as root:
        venv.EnvBuilder(with_pip=True).create(root)
        py = Path(root) / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
        subprocess.run([str(py), "-m", "pip", "--disable-pip-version-check", "install", "--no-index",
                        "--no-deps", str(WHEEL)], check=True)
        args = ["--verify"] if opts.verify else ["--serve", "--port", str(opts.port)]
        try:
            subprocess.run([str(py), str(ROOT/"demo"/"host.py"), *args], check=True)
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()

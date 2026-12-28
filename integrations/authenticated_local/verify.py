"""Run local integration checks and print a machine-readable test summary."""
from importlib import metadata
import json
from pathlib import Path
import sys
import unittest


class ReportResult(unittest.TextTestResult):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.outcomes = []

    def addSuccess(self, test):
        super().addSuccess(test)
        self.outcomes.append({"test": test.id(), "outcome": "passed"})

    def addFailure(self, test, err):
        super().addFailure(test, err)
        self.outcomes.append({"test": test.id(), "outcome": "failed"})

    def addError(self, test, err):
        super().addError(test, err)
        self.outcomes.append({"test": test.id(), "outcome": "error"})

    def addSkip(self, test, reason):
        super().addSkip(test, reason)
        self.outcomes.append({"test": test.id(), "outcome": "skipped"})


def main():
    root = Path(__file__).resolve().parent
    suite = unittest.defaultTestLoader.discover(str(root), pattern="test_*.py")
    result = unittest.TextTestRunner(
        stream=sys.stderr, verbosity=1, resultclass=ReportResult
    ).run(suite)
    evidence = {
        "installed_guardrail_version": metadata.version("prompt-guardrail-defense"),
        "transport": "localhost IPv4 HTTP only, ephemeral per-task/revision bearer",
        "scope": "fixed local synthetic tool; no external or production effects",
        "tests_run": result.testsRun,
        "passed": sum(x["outcome"] == "passed" for x in result.outcomes),
        "failures": len(result.failures),
        "errors": len(result.errors),
        "skips": len(result.skipped),
        "cases": result.outcomes,
        "status": "PASS" if result.wasSuccessful() and not result.skipped else "NOT_PASS",
    }
    print(json.dumps(evidence, indent=2))
    return 0 if evidence["status"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())

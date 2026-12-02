"""Repeatable D3 verification; writes machine-readable evidence to reports/."""
import argparse
from datetime import datetime, timezone
import importlib.util
import json
from pathlib import Path
import platform
import sys
import unittest


class RecordedResult(unittest.TextTestResult):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.observations = []

    def addSuccess(self, test):
        super().addSuccess(test)
        self.observations.append({"id": test.id(), "result": "PASS"})

    def addFailure(self, test, err):
        super().addFailure(test, err)
        self.observations.append({"id": test.id(), "result": "FAIL", "detail": self._exc_info_to_string(err, test)})

    def addError(self, test, err):
        super().addError(test, err)
        self.observations.append({"id": test.id(), "result": "ERROR", "detail": self._exc_info_to_string(err, test)})

    def addSkip(self, test, reason):
        super().addSkip(test, reason)
        self.observations.append({"id": test.id(), "result": "SKIP", "detail": reason})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--coverage", action="store_true", help="Requires the optional coverage package")
    args = parser.parse_args()
    base = Path(__file__).resolve().parent
    output = base / "reports"
    output.mkdir(exist_ok=True)
    cov = None
    if args.coverage:
        import coverage
        cov = coverage.Coverage(branch=True, data_file=str(output / ".coverage"),
            source=["modules", "hospital_monitoring", "main", "gui", "integration", "run_d3", "monitoring_gui", "reference_simulator"])
        cov.start()
    suite = unittest.defaultTestLoader.discover(str(base / "tests"), top_level_dir=str(base))
    started = datetime.now(timezone.utc)
    with (output / "test-output.txt").open("w", encoding="utf-8") as stream:
        result = unittest.TextTestRunner(stream=stream, verbosity=2, resultclass=RecordedResult).run(suite)
    ended = datetime.now(timezone.utc)
    evidence = {"started_utc": started.isoformat(), "finished_utc": ended.isoformat(),
        "python": sys.version, "platform": platform.platform(), "tests_run": result.testsRun,
        "failures": len(result.failures), "errors": len(result.errors), "skipped": len(result.skipped),
        "successful": result.wasSuccessful(), "elapsed_seconds": (ended - started).total_seconds(),
        "tests": result.observations}
    (output / "test-results.json").write_text(json.dumps(evidence, indent=2), encoding="utf-8")
    if cov:
        cov.stop()
        cov.save()
        cov.json_report(outfile=str(output / "coverage.json"))
        with (output / "coverage.txt").open("w", encoding="utf-8") as stream:
            cov.report(file=stream, show_missing=True)
    print(json.dumps({k: v for k, v in evidence.items() if k != "tests"}, indent=2))
    raise SystemExit(0 if result.wasSuccessful() else 1)


if __name__ == "__main__":
    main()

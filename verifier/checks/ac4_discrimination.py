#!/usr/bin/env python3
"""AC4 discrimination checker skeleton (integration point, intentionally not implemented here).

The independent verifier author did NOT read reference/, alternate/ or mutants/.
The actual variant matrix (reference PASS, alternate PASS, every mutant FAIL,
starter FAIL on new-contract tests) must be executed by the integrator's
variant runner under scripts/ (for example scripts/ac4_runner.py), which owns
starting the service per variant, applying patches to throw-away copies and
collecting logs under docs/evidence/ac4/.

This file only delegates, so the real implementation never depends on solution
internals inside verifier/.  Exit codes:
  0  runner finished and reported all expected discriminations
  1  runner finished and reported a failed discrimination
  2  runner missing / not integrated yet (AC4 PENDING, not a pass)
  3  runner could not be executed
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:  # pragma: no cover
    pass

HERE = Path(__file__).resolve()
REPO = Path(os.environ.get("LABSLOT_REPO_ROOT", str(HERE.parents[2]))).resolve()
DEFAULT_RUNNER = REPO / "scripts" / "ac4_runner.py"


def main() -> int:
    parser = argparse.ArgumentParser(description="AC4 discrimination delegation skeleton")
    parser.add_argument(
        "--runner",
        default=os.environ.get("LABSLOT_AC4_RUNNER") or str(DEFAULT_RUNNER),
        help="path to the integrator-owned variant runner (default: scripts/ac4_runner.py)",
    )
    parser.add_argument(
        "--evidence-dir",
        default=str(REPO / "docs" / "evidence" / "ac4"),
        help="directory the runner should write its logs to",
    )
    parser.add_argument("passthrough", nargs=argparse.REMAINDER)
    args = parser.parse_args()

    runner = Path(args.runner)
    if not runner.is_file():
        print(f"[PENDING] AC4 variant runner not found: {runner}")
        print(
            "AC4 is not evaluated by this skeleton. Implement scripts/ac4_runner.py "
            "(or set LABSLOT_AC4_RUNNER) so that it runs the black-box verifier against "
            "throw-away copies of: starter, reference, alternate and every mutants/*.patch, "
            "and records the expected pass/fail matrix under docs/evidence/ac4/."
        )
        print("AC4 PENDING (runner missing)")
        return 2

    command = [sys.executable, str(runner), "--evidence-dir", args.evidence_dir]
    passthrough = list(args.passthrough)
    if passthrough and passthrough[0] == "--":
        passthrough = passthrough[1:]
    command.extend(passthrough)
    try:
        completed = subprocess.run(command, cwd=str(REPO))
    except Exception as exc:  # pragma: no cover - diagnostic
        print(f"[FAIL] could not execute AC4 runner: {type(exc).__name__}: {exc}")
        return 3
    if completed.returncode == 0:
        print("AC4 PASS (reported by runner)")
        return 0
    print(f"AC4 FAIL (runner exit code {completed.returncode})")
    return 1


if __name__ == "__main__":
    sys.exit(main())

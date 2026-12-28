#!/usr/bin/env python3
"""AC4 discrimination matrix: reference PASS, alternate PASS, six mutants KILLED.

Every row is produced by a fresh variant run (scripts/run_variant.py), with a
throw-away copy of starter, a throw-away database and the same black-box
verifier suite. Raw pytest output and JUnit XML are stored under docs/evidence/ac4.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
RUNNER = REPO / "scripts" / "run_variant.py"

PASS_VARIANTS = ["reference", "alternate"]
MUTANTS = [
    ("m1_trust_body_role", r"forg|spoof|role|body|identity"),
    ("m2_app_layer_conflict", r"concurr|race|parallel"),
    ("m3_partial_set_commit", r"atomic|partial|rollback|set|package|rotor"),
    ("m4_eligibility_at_creation", r"creation|start|eligib|expired|past|future|authoriz"),
    ("m5_accept_expired_offer", r"expire|expiry|reoffer|offer"),
    ("m6_repeated_rounding", r"round|bill|price|half|cross|multi"),
]


def read_junit(path: Path) -> dict:
    if not path.is_file():
        return {"tests": 0, "failures": 0, "errors": 0, "skipped": 0, "failed_tests": []}
    root = ET.parse(path).getroot()
    suites = [root] if root.tag == "testsuite" else list(root.findall("testsuite"))
    failed: list[str] = []
    tests = failures = errors = skipped = 0
    for suite in suites:
        tests += int(suite.attrib.get("tests", 0))
        failures += int(suite.attrib.get("failures", 0))
        errors += int(suite.attrib.get("errors", 0))
        skipped += int(suite.attrib.get("skipped", 0))
        for case in suite.findall("testcase"):
            if case.find("failure") is not None or case.find("error") is not None:
                failed.append(f"{case.attrib.get('classname', '')}::{case.attrib.get('name', '')}")
    return {"tests": tests, "failures": failures, "errors": errors, "skipped": skipped, "failed_tests": failed}


def run_variant(variant: str, evidence: Path, offer_ttl: str, extra: list[str]) -> dict:
    junit = evidence / f"junit_{variant}.xml"
    log = evidence / f"log_{variant}.txt"
    command = [sys.executable, str(RUNNER), "--variant", variant, "--junit", str(junit),
               "--offer-ttl", offer_ttl, "--skip-ui", "--pytest", "verifier/tests",
               "--pytest-arg=-ra", *[a if a.startswith("--pytest-arg") else "--pytest-arg=" + a for a in extra]]
    started = time.time()
    with log.open("wb") as handle:
        completed = subprocess.run(command, cwd=REPO, stdout=handle, stderr=subprocess.STDOUT)
    stats = read_junit(junit)
    return {"variant": variant, "exit": completed.returncode, "seconds": round(time.time() - started, 1),
            "log": str(log.relative_to(REPO)), **stats}


def main() -> int:
    parser = argparse.ArgumentParser(description="AC4 discrimination matrix")
    parser.add_argument("--evidence-dir", default=str(REPO / "docs" / "evidence" / "ac4"))
    parser.add_argument("--offer-ttl", default=os.environ.get("LABSLOT_OFFER_TTL_SECONDS", "5"))
    parser.add_argument("--extra", action="append", default=[], help="extra pytest arg")
    args = parser.parse_args()
    evidence = Path(args.evidence_dir)
    evidence.mkdir(parents=True, exist_ok=True)
    rows: list[dict] = []
    ok = True
    for variant in PASS_VARIANTS:
        row = run_variant(variant, evidence, args.offer_ttl, args.extra)
        row["expected"] = "PASS"
        passed = row["exit"] == 0 and row["failures"] == 0 and row["errors"] == 0 and row["tests"] > 0
        row["verdict"] = "PASS" if variant == "reference" and passed else ("ALTERNATE PASS" if passed else "FAIL")
        if not passed:
            ok = False
        rows.append(row)
        print(f"[AC4] {variant}: {row['verdict']} (tests={row['tests']} failures={row['failures']} "
              f"errors={row['errors']} skipped={row['skipped']} exit={row['exit']} {row['seconds']}s)")
        if not passed and row["failed_tests"]:
            print("        failed: " + "; ".join(row["failed_tests"][:8]))
    for variant, pattern in MUTANTS:
        row = run_variant(variant, evidence, args.offer_ttl, args.extra)
        row["expected"] = "KILLED"
        killers = [name for name in row["failed_tests"] if re.search(pattern, name, re.IGNORECASE)]
        killed = row["exit"] != 0 and (row["failures"] + row["errors"]) > 0 and bool(killers)
        row["verdict"] = "KILLED" if killed else "SURVIVED"
        row["killer_tests"] = killers
        if not killed:
            ok = False
        rows.append(row)
        print(f"[AC4] {variant}: {row['verdict']} by {len(killers)} matching killer test(s) "
              f"(total failed={len(row['failed_tests'])} tests={row['tests']} exit={row['exit']} {row['seconds']}s)")
        for name in killers[:5]:
            print(f"        - {name}")
        if not killed and row["failed_tests"]:
            print("        other failures: " + "; ".join(row["failed_tests"][:8]))
    summary = {"offer_ttl_seconds": args.offer_ttl, "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
               "all_expected": ok, "rows": rows}
    (evidence / "ac4_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    lines = [f"offer_ttl_seconds={args.offer_ttl}", f"all_expected={ok}"]
    for row in rows:
        lines.append(f"{row['variant']}\t{row['expected']}\t{row['verdict']}\ttests={row['tests']}\t"
                     f"failed={len(row['failed_tests'])}\texit={row['exit']}\tseconds={row['seconds']}")
        for name in row.get("killer_tests", [])[:5]:
            lines.append(f"  killer\t{name}")
    (evidence / "ac4_summary.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"[AC4] all_expected={ok}; summary: {evidence / 'ac4_summary.txt'}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())

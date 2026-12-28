#!/usr/bin/env python3
"""AC1 packet integrity checker for LabSlot delivery 8248.

Checks (static, no network):
  * TASK / starter / reference / alternate / mutants / verifier layout exists
  * the four change orders C1-C4 are defined in TASK.md
  * reference/solution.patch applies cleanly with git apply --check to a temp copy of starter
  * starter/backend imports (run this checker in an environment with starter dependencies)
  * verifier/tests never references solution internals or imports application code
  * writes docs/evidence/ac1/manifest.json with sha256 of key files

Exit code 0 = AC1 PASS, 1 = AC1 FAIL.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:  # pragma: no cover
    pass

HERE = Path(__file__).resolve()
REPO = Path(os.environ.get("LABSLOT_REPO_ROOT", str(HERE.parents[2]))).resolve()
EVIDENCE = REPO / "docs" / "evidence" / "ac1"
MANIFEST = EVIDENCE / "manifest.json"


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def run(cmd: list[str], cwd: Path, timeout: int = 180, env: dict | None = None):
    try:
        proc = subprocess.run(
            cmd, cwd=str(cwd), capture_output=True, text=True, timeout=timeout,
            env=env, encoding="utf-8", errors="replace",
        )
        return proc.returncode, (proc.stdout or "").strip(), (proc.stderr or "").strip()
    except Exception as exc:  # pragma: no cover - diagnostic
        return 999, "", f"{type(exc).__name__}: {exc}"


def check_layout() -> tuple[bool, str]:
    missing = []
    required = [
        "TASK.md",
        "starter/backend",
        "starter/frontend",
        "reference/solution.patch",
        "alternate/solution.patch",
        "mutants",
        "verifier/conftest.py",
        "verifier/_util.py",
        "verifier/AUTHORSHIP.md",
        "verifier/tests/test_legacy.py",
        "verifier/tests/test_c1_team.py",
        "verifier/tests/test_c2_package.py",
        "verifier/tests/test_c3_waitlist.py",
        "verifier/tests/test_c4_pricing.py",
        "verifier/tests/test_concurrency.py",
        "verifier/tests/test_ui.py",
        "verifier/checks/ac1_packet.py",
        "verifier/checks/ac3_assurance.py",
        "verifier/checks/ac4_discrimination.py",
        "verifier/checks/ac5_provenance.py",
    ]
    for rel in required:
        if not (REPO / rel).exists():
            missing.append(rel)
    mutants = sorted((REPO / "mutants").glob("*.patch")) if (REPO / "mutants").is_dir() else []
    if not mutants:
        missing.append("mutants/*.patch (at least one defective variant)")
    if not (REPO / "starter" / "backend" / "app").is_dir():
        missing.append("starter/backend/app")
    if missing:
        return False, "missing: " + ", ".join(missing)
    return True, f"layout complete; {len(mutants)} mutant patch(es)"


def check_task_orders() -> tuple[bool, str]:
    task_path = REPO / "TASK.md"
    if not task_path.is_file():
        return False, "TASK.md missing"
    text = task_path.read_text(encoding="utf-8", errors="replace")
    keywords = {
        "C1": ["授权", "team"],
        "C2": ["转子", "rotor"],
        "C3": ["候补", "waitlist"],
        "C4": ["计费", "price"],
    }
    problems = []
    for order, words in keywords.items():
        if not re.search(rf"^###\s*{order}\b", text, flags=re.M):
            problems.append(f"{order}: heading '### {order}' not found")
            continue
        section = re.split(rf"^###\s*{order}\b", text, maxsplit=1, flags=re.M)[1]
        section = re.split(r"^###\s*C\d\b", section, maxsplit=1, flags=re.M)[0]
        if not any(word.lower() in section.lower() for word in words):
            problems.append(f"{order}: section does not mention {words}")
    if problems:
        return False, "; ".join(problems)
    return True, "C1, C2, C3, C4 sections are all defined in TASK.md"


def _ignore(_dir, names):
    skip = {
        "node_modules", ".venv", "venv", "__pycache__", ".pytest_cache",
        ".mypy_cache", ".ruff_cache", ".git", ".next",
    }
    return [n for n in names if n in skip]


def check_reference_patch() -> tuple[bool, str]:
    patch = REPO / "reference" / "solution.patch"
    starter = REPO / "starter"
    if not patch.is_file():
        return False, "reference/solution.patch missing"
    if not starter.is_dir():
        return False, "starter/ missing"
    tmp = Path(tempfile.mkdtemp(prefix="labslot-ac1-"))
    try:
        copy = tmp / "starter"
        shutil.copytree(starter, copy, ignore=_ignore)
        code, out, err = run(["git", "apply", "--check", "--whitespace=nowarn", str(patch)], copy)
        if code != 0 and "not a git repository" in (out + err).lower():
            run(["git", "init", "-q"], copy)
            code, out, err = run(["git", "apply", "--check", "--whitespace=nowarn", str(patch)], copy)
        if code != 0:
            return False, f"git apply --check failed (exit {code}): {(err or out)[:600]}"
        return True, "git apply --check is clean on a temporary copy of starter"
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def check_starter_import() -> tuple[bool, str]:
    backend = REPO / "starter" / "backend"
    if not (backend / "app").is_dir():
        return False, "starter/backend/app missing"
    env = dict(os.environ)
    env["PYTHONPATH"] = str(backend) + os.pathsep + env.get("PYTHONPATH", "")
    env.setdefault("PYTHONDONTWRITEBYTECODE", "1")
    code, out, err = run(
        [sys.executable, "-c", "import app, app.main; print('import-ok')"],
        backend, timeout=120, env=env,
    )
    if code != 0 or "import-ok" not in out:
        return False, f"import app.main failed (exit {code}): {(err or out)[:600]}"
    return True, "import app, app.main succeeded"


def check_verifier_independence() -> tuple[bool, str]:
    tests_dir = REPO / "verifier" / "tests"
    if not tests_dir.is_dir():
        return False, "verifier/tests missing"
    banned = [
        r"reference/", r"alternate/", r"mutants/", r"solution\.patch",
        r"starter/backend", r"verifier/checks/", r"\bfrom\s+app\b", r"\bimport\s+app\b",
        r"\bflask\b", r"\bfastapi\b",
    ]
    hits = []
    files = sorted(tests_dir.glob("*.py"))
    for path in files:
        text = path.read_text(encoding="utf-8", errors="replace")
        for pattern in banned:
            match = re.search(pattern, text, flags=re.I)
            if match:
                line_no = text[: match.start()].count("\n") + 1
                hits.append(f"{path.relative_to(REPO)}:{line_no} matches /{pattern}/")
    if hits:
        return False, "; ".join(hits[:8])
    return True, f"{len(files)} test modules contain no solution-path or application-import references"


def collect_key_files() -> list[str]:
    rels: list[str] = []
    fixed = [
        "TASK.md",
        "reference/solution.patch",
        "alternate/solution.patch",
        "starter/backend/app/main.py",
        "starter/backend/tests/test_legacy.py",
        "starter/frontend/package.json",
        "verifier/conftest.py",
        "verifier/_util.py",
        "verifier/pytest.ini",
        "verifier/AUTHORSHIP.md",
        "verifier/REVIEW.md",
        "verifier/checks/ac1_packet.py",
        "verifier/checks/ac3_assurance.py",
        "verifier/checks/ac4_discrimination.py",
        "verifier/checks/ac5_provenance.py",
        "verifier/checks/EVIDENCE_CONVENTION.md",
        "verifier/tests/test_legacy.py",
        "verifier/tests/test_c1_team.py",
        "verifier/tests/test_c2_package.py",
        "verifier/tests/test_c3_waitlist.py",
        "verifier/tests/test_c4_pricing.py",
        "verifier/tests/test_concurrency.py",
        "verifier/tests/test_ui.py",
        "PROVENANCE.md",
        "THIRD_PARTY_NOTICES.md",
        "LICENSE",
        "LICENSE-DOCS",
        "LICENSE-DOCS.md",
    ]
    for rel in fixed:
        if (REPO / rel).is_file():
            rels.append(rel)
    mutants_dir = REPO / "mutants"
    if mutants_dir.is_dir():
        for path in sorted(mutants_dir.glob("*.patch")):
            rels.append(path.relative_to(REPO).as_posix())
    seen = set()
    unique = []
    for rel in rels:
        if rel not in seen:
            seen.add(rel)
            unique.append(rel)
    return unique


def main() -> int:
    checks: dict[str, dict] = {}
    for name, fn in (
        ("layout", check_layout),
        ("task_orders", check_task_orders),
        ("reference_patch_check", check_reference_patch),
        ("starter_import", check_starter_import),
        ("verifier_independence", check_verifier_independence),
    ):
        try:
            ok, detail = fn()
        except Exception as exc:  # pragma: no cover - defensive
            ok, detail = False, f"{type(exc).__name__}: {exc}"
        checks[name] = {"ok": bool(ok), "detail": detail}
        print(f"[{'OK' if ok else 'FAIL'}] {name}: {detail}")

    files: dict[str, dict] = {}
    for rel in collect_key_files():
        path = REPO / rel
        files[rel] = {"sha256": sha256_file(path), "size": path.stat().st_size}

    all_ok = all(item["ok"] for item in checks.values())
    manifest = {
        "schema": "labslot-ac1-manifest/v1",
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "repo_root": str(REPO),
        "result": "PASS" if all_ok else "FAIL",
        "checks": checks,
        "files": files,
    }
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    MANIFEST.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"manifest: {MANIFEST} ({len(files)} files hashed)")
    print("AC1 PASS" if all_ok else "AC1 FAIL")
    return 0 if all_ok else 1


if __name__ == "__main__":
    sys.exit(main())

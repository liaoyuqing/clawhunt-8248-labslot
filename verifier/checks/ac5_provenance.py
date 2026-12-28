#!/usr/bin/env python3
"""AC5 provenance / licensing checker for LabSlot delivery 8248.

Checks that PROVENANCE.md, THIRD_PARTY_NOTICES.md, LICENSE, LICENSE-DOCS and
docs/licenses/ exist, are non-empty, point at each other, and contain the key
declarations required by the order (source traceability, synthetic data,
authorisation for AI training and evaluation, third-party licenses).
Exit 0 = AC5 PASS, 1 = AC5 FAIL.
"""
from __future__ import annotations

import os
import re
import sys
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:  # pragma: no cover
    pass

HERE = Path(__file__).resolve()
REPO = Path(os.environ.get("LABSLOT_REPO_ROOT", str(HERE.parents[2]))).resolve()

THIRD_PARTY_COMPONENTS = (
    "fastapi", "react", "vite", "postgresql", "postgres", "playwright", "httpx",
    "pytest", "sqlalchemy", "uvicorn", "pydantic", "node", "typescript", "starlette",
)
LICENSE_MARKERS = (
    "MIT License", "Apache License", "BSD", "Permission is hereby granted", "GNU",
    "Mozilla Public License", "Creative Commons", "CC BY", "ISC License", "PostgreSQL License",
)


def read(path: Path, problems: list[str], label: str) -> str:
    if not path.is_file():
        problems.append(f"{label} missing: {path.relative_to(REPO).as_posix()}")
        return ""
    text = path.read_text(encoding="utf-8", errors="replace").strip()
    if len(text) < 50:
        problems.append(f"{label} is empty or too short ({len(text)} chars)")
    return text


def find_license_docs(problems: list[str]) -> Path | None:
    for rel in (
        "LICENSE-DOCS",
        "LICENSE-DOCS.md",
        "LICENSE_DOCS.md",
        "LICENSE_DOCS",
        "docs/LICENSE-DOCS.md",
        "docs/LICENSE-DOCS",
    ):
        path = REPO / rel
        if path.is_file():
            return path
    problems.append("LICENSE-DOCS (or LICENSE-DOCS.md / docs/LICENSE-DOCS.md) missing")
    return None


def main() -> int:
    problems: list[str] = []

    provenance = read(REPO / "PROVENANCE.md", problems, "PROVENANCE.md")
    notices = read(REPO / "THIRD_PARTY_NOTICES.md", problems, "THIRD_PARTY_NOTICES.md")
    license_text = read(REPO / "LICENSE", problems, "LICENSE")
    license_docs_path = find_license_docs(problems)
    license_docs = (
        read(license_docs_path, problems, license_docs_path.relative_to(REPO).as_posix())
        if license_docs_path is not None
        else ""
    )

    licenses_dir = REPO / "docs" / "licenses"
    license_files: list[Path] = []
    if not licenses_dir.is_dir():
        problems.append("docs/licenses/ directory missing")
    else:
        license_files = sorted(p for p in licenses_dir.rglob("*") if p.is_file())
        if not license_files:
            problems.append("docs/licenses/ contains no files")
        for path in license_files:
            if path.stat().st_size < 50:
                problems.append(f"docs/licenses file is empty/too small: {path.relative_to(REPO).as_posix()}")

    # LICENSE must look like a real license.
    if license_text:
        if len(license_text) < 200 or not any(marker.lower() in license_text.lower() for marker in LICENSE_MARKERS):
            problems.append("LICENSE does not look like a recognised license text (>=200 chars, known marker)")

    # PROVENANCE declarations.
    if provenance:
        low = provenance.lower()
        if not ("合成" in provenance or "synthetic" in low):
            problems.append("PROVENANCE.md must state that the data/material is synthetic (合成数据)")
        has_ai = any(word in low for word in ("ai", "人工智能", "模型", "model"))
        has_train = ("训练" in provenance) or ("training" in low)
        has_eval = any(word in low for word in ("评测", "评估", "evaluation", "evaluate", "基准", "benchmark"))
        if not (has_ai and has_train and has_eval):
            problems.append(
                "PROVENANCE.md must authorise AI training and evaluation use (AI/模型 + 训练/training + 评测/evaluation)"
            )
        if not any(word in low for word in ("license", "许可", "授权")):
            problems.append("PROVENANCE.md must state the license/authorisation terms")
        for word in ("starter",):
            if word not in low:
                problems.append("PROVENANCE.md must describe the origin of starter/")
        if not ("reference" in low or "参考解" in provenance):
            problems.append("PROVENANCE.md must describe the origin of the reference solution")
        if not ("alternate" in low or "替代" in provenance):
            problems.append("PROVENANCE.md must describe the origin of the alternate solution")

    # Cross references (point at each other).
    if provenance:
        if "THIRD_PARTY_NOTICES" not in provenance:
            problems.append("PROVENANCE.md must reference THIRD_PARTY_NOTICES.md")
        if "LICENSE" not in provenance:
            problems.append("PROVENANCE.md must reference LICENSE")
        if not ("LICENSE-DOCS" in provenance or "docs/licenses" in provenance or "LICENSE_DOCS" in provenance):
            problems.append("PROVENANCE.md must reference LICENSE-DOCS or docs/licenses/")
    if notices:
        low = notices.lower()
        if "LICENSE" not in notices:
            problems.append("THIRD_PARTY_NOTICES.md must reference LICENSE")
        if not ("PROVENANCE" in notices or "LICENSE-DOCS" in notices or "docs/licenses" in notices):
            problems.append("THIRD_PARTY_NOTICES.md must reference PROVENANCE.md, LICENSE-DOCS or docs/licenses/")
        mentioned = [name for name in THIRD_PARTY_COMPONENTS if name in low]
        if len(mentioned) < 3:
            problems.append(
                "THIRD_PARTY_NOTICES.md should list third-party components (>=3 of "
                + ", ".join(THIRD_PARTY_COMPONENTS[:8])
                + f"); found {mentioned}"
            )
        markers = [marker for marker in LICENSE_MARKERS if marker.lower() in low]
        if not markers:
            problems.append("THIRD_PARTY_NOTICES.md does not name any third-party license (MIT/Apache/BSD/...)")
    if license_docs:
        if "LICENSE" not in license_docs:
            problems.append("LICENSE-DOCS must reference LICENSE")
        if not ("PROVENANCE" in license_docs or "THIRD_PARTY" in license_docs or "docs/licenses" in license_docs):
            problems.append("LICENSE-DOCS must reference PROVENANCE.md, THIRD_PARTY_NOTICES.md or docs/licenses/")
        if not any(marker.lower() in license_docs.lower() for marker in LICENSE_MARKERS + ("许可", "license", "CC BY")):
            problems.append("LICENSE-DOCS must contain license terms/markers")
    if license_files:
        combined = (provenance + "\n" + notices + "\n" + license_docs).lower()
        if "docs/licenses" not in combined:
            problems.append("PROVENANCE/THIRD_PARTY_NOTICES/LICENSE-DOCS must point to docs/licenses/")
        if not any(path.name.lower() in combined for path in license_files):
            problems.append(
                "no docs/licenses/ file name is referenced from PROVENANCE.md, THIRD_PARTY_NOTICES.md or LICENSE-DOCS"
            )

    if problems:
        for item in problems:
            print(f"[FAIL] {item}")
        print(f"AC5 FAIL ({len(problems)} problem(s))")
        return 1
    print(f"[OK] PROVENANCE.md, THIRD_PARTY_NOTICES.md, LICENSE, {license_docs_path.relative_to(REPO).as_posix()} present and cross-referenced")
    print(f"[OK] docs/licenses/ contains {len(license_files)} file(s): {', '.join(p.name for p in license_files[:8])}")
    print("[OK] source/synthetic-data/AI-training-evaluation/third-party-license declarations present")
    print("AC5 PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())

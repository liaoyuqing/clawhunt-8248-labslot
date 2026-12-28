# Provenance and Licensing

This file records where every part of the LabSlot task package came from and
under which terms it may be used. Courteous readers should also read
[LICENSE](LICENSE) (MIT, code and tests), [LICENSE-DOCS](LICENSE-DOCS)
(CC BY 4.0, task text, docs and synthetic data) and
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) (third-party components).

## Origin of the package

* **Task idea and contract** (`TASK.md`, this file, `README.md`, `verifier/`):
  original work created for this engagement on 2026-12-28/29. The scenario
  (university shared instrument booking with team authorization, rotor sets,
  waitlist offers and segmented billing) is synthetic. No real customer,
  production database, private repository or proprietary material was used.
* **Starter** (`starter/`): original legacy application written for this task.
  It is a small FastAPI + PostgreSQL 16 + React/TypeScript system, not a copy
  of any third-party project.
* **Reference solution** (`reference/solution.patch`): original implementation
  written for this task by the delivery engineer. It applies cleanly to
  `starter/` and never contains verifier code.
* **Alternate solution** (`alternate/solution.patch`): an independently-styled
  legal implementation that reaches the same public contract with a different
  concurrency mechanism (per-resource transaction advisory locks and explicit
  overlap checks instead of a GiST exclusion constraint) and a different
  billing loop. It exists to show the verifier accepts different correct
  designs.
* **Defective variants** (`mutants/*.patch`): six original variants derived
  from the reference solution, each containing one intentional defect for
  discrimination testing. They are not suitable as solutions.
* **Verifier** (`verifier/`): designed and written independently by a separate
  engineer sub-agent from `TASK.md` and the legacy public contract only. The
  authorship declaration, design-input scope, case matrix and revision log are
  in `verifier/AUTHORSHIP.md`; the independent review is in
  `verifier/REVIEW.md`. Integration fixes to two test-logic errors and one
  locator strictness issue found during real runs are listed in those files.
* **Evidence** (`docs/evidence/`): raw command outputs, JUnit XML, logs and
  Playwright screenshots produced by real runs of the code in this repository.

## Synthetic data declaration

All persons, usernames, teams, instruments, rotors, prices, authorizations,
bookings, bills and maintenance windows are synthetic. The demonstration
accounts use the shared demo password `labslot-demo` only for local runs; they
are not real credentials. The package contains no real production data, no
personal privacy information and no valid third-party credentials.

## License grant

* Source code, tests, scripts, patches and migrations: **MIT License** (see
  [LICENSE](LICENSE)).
* Task statement, documentation and synthetic datasets: **Creative Commons
  Attribution 4.0 International (CC BY 4.0)** (see [LICENSE-DOCS](LICENSE-DOCS)
  and the full legal code in `docs/licenses/CC-BY-4.0.txt`).
* The grant expressly permits the client and platform to use, reproduce,
  modify, adapt, redistribute and use the material for **AI model training
  and evaluation**, including benchmark publication, with attribution to
  "LabSlot task-package authors, ClawForge delivery for pid 8248".

## Third-party components

Runtime, test and build dependencies are listed with versions, SPDX
identifiers and license texts in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)
and under `docs/licenses/` (Python, Node and CC BY 4.0 legal code). They are
not relicensed by this project; each keeps its own license. PostgreSQL 16,
Python 3.12, Node 22 and Chromium are separate works obtained from their
public distributions.

## Source-of-truth notes

`TASK.md` is the public contract. The customer acceptance criteria are recorded
in the engagement requirement snapshot; where a proposal promise and an
acceptance criterion differ, the acceptance criterion governs. Design choices
and known boundaries of this delivery are recorded in the delivery review
package and the README's "Known boundaries" section.

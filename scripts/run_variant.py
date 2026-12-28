#!/usr/bin/env python3
"""Stage one implementation variant in a throw-away directory, start it on a
throw-away PostgreSQL database and run the black-box verifier against it.

The variant never touches the repository or the default seed database.
"""
from __future__ import annotations

import argparse
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
import uuid
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

REPO = Path(__file__).resolve().parents[1]
STARTER = REPO / "starter"
DEFAULT_ADMIN_DSN = os.environ.get("LABSLOT_ADMIN_DSN", "postgresql://labslot:demo@db:5432/postgres")


def dsn_with_db(dsn: str, database: str) -> str:
    parts = urlsplit(dsn)
    return urlunsplit((parts.scheme, parts.netloc, "/" + database, parts.query, parts.fragment))


def find_patch(variant: str) -> Path | None:
    if variant == "starter":
        return None
    if variant == "reference":
        patch = REPO / "reference" / "solution.patch"
        return patch if patch.is_file() else None
    if variant == "alternate":
        patch = REPO / "alternate" / "solution.patch"
        return patch if patch.is_file() else None
    for patch in sorted((REPO / "mutants").glob("*.patch")):
        if patch.stem == variant or patch.stem.startswith(variant + "_") or patch.name == variant:
            return patch
    return None


def free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("", 0))
        return int(sock.getsockname()[1])


def wait_health(url: str, proc: subprocess.Popen, log_path: Path, timeout: float = 60.0) -> None:
    deadline = time.time() + timeout
    last_error = ""
    while time.time() < deadline:
        if proc.poll() is not None:
            tail = log_path.read_text(encoding="utf-8", errors="replace")[-3000:] if log_path.is_file() else ""
            raise RuntimeError(f"server exited early with {proc.returncode}: {tail}")
        try:
            with urllib.request.urlopen(url + "/api/health", timeout=2) as response:
                if response.status == 200:
                    return
        except Exception as exc:  # noqa: BLE001
            last_error = f"{type(exc).__name__}: {exc}"
            time.sleep(0.4)
    raise RuntimeError(f"server did not become healthy: {last_error}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run the LabSlot verifier against one variant")
    parser.add_argument("--variant", required=True, help="starter, reference, alternate or a mutant stem")
    parser.add_argument("--pytest", nargs="*", default=["verifier/tests"], help="pytest targets (default: verifier/tests)")
    parser.add_argument("--pytest-arg", action="append", default=[], help="extra pytest argument (repeatable)")
    parser.add_argument("--junit", default="", help="write JUnit XML to this path")
    parser.add_argument("--offer-ttl", default=os.environ.get("LABSLOT_OFFER_TTL_SECONDS", "5"))
    parser.add_argument("--frontend-dir", default=os.environ.get("LABSLOT_FRONTEND_DIR", ""),
                        help="directory whose dist/ is served as the built SPA")
    parser.add_argument("--skip-ui", action="store_true", help="do not forward LABSLOT_UI")
    parser.add_argument("--keep", action="store_true", help="keep the temp dir and database for debugging")
    parser.add_argument("--quiet", action="store_true")
    args = parser.parse_args(argv)

    patch = find_patch(args.variant)
    if args.variant not in ("starter", "reference", "alternate") and patch is None:
        print(f"unknown variant: {args.variant}", file=sys.stderr)
        return 2
    if args.variant in ("reference", "alternate") and patch is None:
        print(f"missing patch for variant: {args.variant}", file=sys.stderr)
        return 2

    try:
        import psycopg  # type: ignore
    except Exception as exc:  # noqa: BLE001
        print(f"psycopg is required to manage throw-away databases: {exc}", file=sys.stderr)
        return 2

    admin_dsn = os.environ.get("LABSLOT_ADMIN_DSN", DEFAULT_ADMIN_DSN)
    tempdir = Path(tempfile.mkdtemp(prefix=f"labslot_{args.variant}_"))
    app_dir = tempdir / "app"
    shutil.copytree(
        STARTER, app_dir, dirs_exist_ok=True,
        ignore=shutil.ignore_patterns("node_modules", "dist", "__pycache__", ".pytest_cache"),
    )
    if args.frontend_dir and (Path(args.frontend_dir) / "dist").is_dir():
        shutil.copytree(Path(args.frontend_dir) / "dist", app_dir / "frontend" / "dist")
    if patch is not None:
        applied = subprocess.run(["git", "apply", "--whitespace=nowarn", str(patch)], cwd=app_dir,
                                 capture_output=True)
        if applied.returncode != 0:
            print(applied.stderr.decode("utf-8", "replace"), file=sys.stderr)
            print(f"failed to apply {patch}", file=sys.stderr)
            return 2

    db_name = f"labslot_{args.variant.replace('-', '_')}_{uuid.uuid4().hex[:8]}"
    db_dsn = dsn_with_db(admin_dsn, db_name)
    log_dir = Path(args.junit).parent if args.junit else REPO / "docs" / "evidence" / "ac4"
    log_dir.mkdir(parents=True, exist_ok=True)
    server_log = log_dir / f"server_{args.variant}_{uuid.uuid4().hex[:6]}.log"
    server_log.touch()

    env = os.environ.copy()
    env.update({
        "DATABASE_URL": db_dsn,
        "WAITLIST_OFFER_TTL_SECONDS": str(args.offer_ttl),
        "PYTHONIOENCODING": "utf-8",
        "PYTHONDONTWRITEBYTECODE": "1",
    })
    if args.frontend_dir and (Path(args.frontend_dir) / "dist").is_dir():
        env["LABSLOT_STATIC_DIR"] = str(app_dir / "frontend" / "dist")
    else:
        env.pop("LABSLOT_STATIC_DIR", None)

    bind_host = os.environ.get("LABSLOT_BIND_HOST", "")
    base_host = os.environ.get("LABSLOT_BASE_HOST") or socket.gethostname()
    port = free_port()
    base_url = f"http://{base_host}:{port}"

    admin = None
    server = None
    exit_code = 2
    try:
        admin = psycopg.connect(admin_dsn, autocommit=True, connect_timeout=10)
        admin.execute(f"CREATE DATABASE {db_name}")
        seeded = subprocess.run([sys.executable, "-m", "app.bootstrap", "--seed"], cwd=app_dir / "backend",
                                env=env, capture_output=True)
        if seeded.returncode != 0:
            print((seeded.stdout + seeded.stderr).decode("utf-8", "replace")[-3000:], file=sys.stderr)
            raise RuntimeError("bootstrap failed")
        with server_log.open("ab") as handle:
            server = subprocess.Popen(
                [sys.executable, "-m", "uvicorn", "app.main:app", "--host", bind_host,
                 "--port", str(port), "--log-level", "warning"],
                cwd=app_dir / "backend", env=env, stdout=handle, stderr=subprocess.STDOUT,
            )
        wait_health(base_url, server, server_log)

        test_env = os.environ.copy()
        test_env.update({
            "LABSLOT_BASE_URL": base_url,
            "LABSLOT_OFFER_TTL_SECONDS": str(args.offer_ttl),
            "PYTHONDONTWRITEBYTECODE": "1",
            "PYTHONIOENCODING": "utf-8",
        })
        if args.skip_ui:
            test_env.pop("LABSLOT_UI", None)
        test_env.setdefault("LABSLOT_EVIDENCE_DIR", str(REPO / "docs" / "evidence" / "ac3" / "ui"))
        command = [sys.executable, "-m", "pytest", *args.pytest, "-q", "-p", "no:cacheprovider"]
        if args.junit:
            command.extend(["--junitxml", args.junit])
        command.extend(args.pytest_arg)
        result = subprocess.run(command, cwd=REPO, env=test_env)
        exit_code = result.returncode
    except Exception as exc:  # noqa: BLE001
        print(f"[run_variant] {args.variant} infrastructure error: {type(exc).__name__}: {exc}", file=sys.stderr)
        exit_code = 2
    finally:
        if server is not None:
            server.terminate()
            try:
                server.wait(timeout=10)
            except Exception:  # noqa: BLE001
                server.kill()
        if admin is not None:
            try:
                if args.keep:
                    print(f"[run_variant] kept database {db_name} and dir {tempdir}")
                else:
                    admin.execute(f"DROP DATABASE IF EXISTS {db_name} WITH (FORCE)")
            except Exception as exc:  # noqa: BLE001
                print(f"[run_variant] database cleanup warning: {exc}", file=sys.stderr)
            admin.close()
        if not args.keep:
            shutil.rmtree(tempdir, ignore_errors=True)
            if server_log.is_file() and server_log.stat().st_size > 0 and exit_code == 2:
                print(f"[run_variant] server log: {server_log}", file=sys.stderr)
    if not args.quiet:
        print(f"[run_variant] variant={args.variant} exit={exit_code}")
    return exit_code


if __name__ == "__main__":
    sys.exit(main())

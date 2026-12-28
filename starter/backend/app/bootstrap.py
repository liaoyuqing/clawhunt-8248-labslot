import argparse
import logging
from pathlib import Path
from typing import Iterable

import psycopg
from psycopg.rows import dict_row

from . import config
from .auth import hash_password

log = logging.getLogger("labslot.bootstrap")
MIGRATIONS_DIR = Path(__file__).resolve().parent / "migrations"

DEMO_PASSWORD = "labslot-demo"

USERS = [
    ("admin", "平台管理员", "admin", 10_000_000),
    ("prof.lin", "林知远", "user", 2_000_000),
    ("chen.yu", "陈雨", "user", 2_000_000),
    ("wang.fang", "王芳", "user", 2_000_000),
    ("prof.zhao", "赵敏", "user", 2_000_000),
    ("li.na", "李娜", "user", 2_000_000),
    ("prof.qian", "钱博", "user", 2_000_000),
    ("sun.li", "孙丽", "user", 2_000_000),
    ("lin.xue", "林雪", "user", 2_000_000),
]

TEAMS = [
    ("光学成像课题组", [
        ("prof.lin", "leader"),
        ("chen.yu", "member"),
        ("wang.fang", "member"),
    ]),
    ("材料表征课题组", [
        ("prof.zhao", "leader"),
        ("li.na", "member"),
    ]),
    ("低温物理课题组", [
        ("prof.qian", "leader"),
        ("sun.li", "member"),
    ]),
]

INSTRUMENTS = [
    ("MIC-01", "研究级光学显微镜", "显微成像", "A栋201", "倒置荧光显微镜，支持明场与荧光成像。", 4000),
    ("SPEC-01", "紫外可见分光光度计", "光谱分析", "B栋105", "波长范围 190–1100 nm，用于溶液吸收光谱测量。", 2400),
    ("CENT-01", "高速冷冻离心机", "样品制备", "C栋302", "最高转速 16000 rpm，需配合角转子使用。", 3000),
    ("CENT-02", "台式高速离心机", "样品制备", "C栋302", "常规样品离心，与 8 孔角转子配套。", 2000),
    ("BAL-01", "分析天平", "称量计量", "B栋108", "万分之一分析天平，防震台面。", 600),
]


def connect():
    return psycopg.connect(config.DATABASE_URL, autocommit=False, row_factory=dict_row)


def run_migrations(conn) -> list[str]:
    conn.execute(
        "CREATE TABLE IF NOT EXISTS schema_migrations (version text PRIMARY KEY, applied_at timestamptz NOT NULL DEFAULT now())"
    )
    conn.commit()
    applied: list[str] = []
    files = sorted(MIGRATIONS_DIR.glob("*.sql"))
    for path in files:
        version = path.name
        exists = conn.execute("SELECT 1 FROM schema_migrations WHERE version = %s", (version,)).fetchone()
        if exists:
            continue
        sql = path.read_text(encoding="utf-8")
        try:
            conn.execute(sql)
            conn.execute("INSERT INTO schema_migrations(version) VALUES (%s)", (version,))
            conn.commit()
            applied.append(version)
        except Exception:
            conn.rollback()
            raise
    return applied


def seed(conn) -> None:
    for username, display_name, role, balance in USERS:
        conn.execute(
            """INSERT INTO users(username, password_hash, display_name, role, personal_balance_cents)
               VALUES (%s, %s, %s, %s, %s)
               ON CONFLICT (username) DO NOTHING""",
            (username, hash_password(DEMO_PASSWORD), display_name, role, balance),
        )
    for team_name, members in TEAMS:
        conn.execute("INSERT INTO teams(name) VALUES (%s) ON CONFLICT (name) DO NOTHING", (team_name,))
        team_id = conn.execute("SELECT id FROM teams WHERE name = %s", (team_name,)).fetchone()["id"]
        for username, role_in_team in members:
            user_id = conn.execute("SELECT id FROM users WHERE username = %s", (username,)).fetchone()["id"]
            conn.execute(
                """INSERT INTO team_members(user_id, team_id, role_in_team) VALUES (%s, %s, %s)
                   ON CONFLICT (user_id) DO NOTHING""",
                (user_id, team_id, role_in_team),
            )
    for code, name, category, location, description, hourly_price_cents in INSTRUMENTS:
        conn.execute(
            """INSERT INTO instruments(code, name, category, location, description, hourly_price_cents)
               VALUES (%s, %s, %s, %s, %s, %s) ON CONFLICT (code) DO NOTHING""",
            (code, name, category, location, description, hourly_price_cents),
        )
    conn.commit()


def reset_database() -> list[str]:
    with connect() as conn:
        conn.execute("DROP SCHEMA IF EXISTS public CASCADE")
        conn.execute("CREATE SCHEMA public")
        conn.commit()
        applied = run_migrations(conn)
        seed(conn)
    return applied


def main(argv: Iterable[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="LabSlot database bootstrap")
    parser.add_argument("--seed", action="store_true", help="insert idempotent demo data")
    parser.add_argument("--reset", action="store_true", help="drop and recreate the public schema, then migrate and seed")
    args = parser.parse_args(list(argv) if argv is not None else None)
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    if args.reset:
        applied = reset_database()
    else:
        with connect() as conn:
            applied = run_migrations(conn)
            if args.seed:
                seed(conn)
    log.info("migrations applied: %s", ", ".join(applied) if applied else "none")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

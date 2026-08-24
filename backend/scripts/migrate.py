"""Supabase 테이블 마이그레이션 실행기.

service_role 키(REST)로는 DDL을 만들 수 없으므로 Postgres 직접 연결(DATABASE_URL)로
migration SQL을 실행한다.

사용법:
    export DATABASE_URL="postgresql://postgres:[PASSWORD]@db.tdksxkntohvmpwnrecno.supabase.co:5432/postgres"
    python scripts/migrate.py
"""

import os
import sys
from pathlib import Path

try:
    import psycopg
except ImportError:
    sys.exit("psycopg 가 필요합니다: pip install psycopg")

SQL_PATH = Path(__file__).resolve().parent.parent / "supabase" / "migrations" / "0001_instagram_watch.sql"


def main() -> int:
    url = os.environ.get("DATABASE_URL")
    if not url:
        sys.exit("DATABASE_URL 환경변수가 필요합니다 (Supabase > Settings > Database > Connection string)")
    if not SQL_PATH.exists():
        sys.exit(f"마이그레이션 SQL을 찾을 수 없습니다: {SQL_PATH}")

    sql = SQL_PATH.read_text(encoding="utf-8")
    with psycopg.connect(url, autocommit=True) as conn:
        with conn.cursor() as cur:
            cur.execute(sql)
    print("마이그레이션 완료:", SQL_PATH.name)
    return 0


if __name__ == "__main__":
    sys.exit(main())

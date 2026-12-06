"""Apply the idempotent ML shadow ClickHouse migration using AES admin config."""

from __future__ import annotations

import re
from contextlib import closing
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.data.pipeline import admin_client


def statements_from(path: Path) -> list[str]:
    sql = re.sub(r"(?m)^\s*--.*(?:\r?\n|$)", "", path.read_text(encoding="utf-8"))
    return [statement.strip() for statement in sql.split(";") if statement.strip()]


def main() -> None:
    migration = ROOT / "database/clickhouse/09_ml_shadow.sql"
    statements = statements_from(migration)
    with closing(admin_client()) as client:
        for statement in statements:
            client.command(statement)
    print(f"Applied {len(statements)} ML shadow migration statements.")


if __name__ == "__main__":
    main()

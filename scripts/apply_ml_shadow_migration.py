"""Apply idempotent ML ClickHouse migrations (09_ml_shadow.sql + 10_ml_techniques.sql)."""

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
    migrations = [
        ROOT / "database/clickhouse/09_ml_shadow.sql",
        ROOT / "database/clickhouse/10_ml_techniques.sql",
    ]
    total = 0
    with closing(admin_client()) as client:
        for migration in migrations:
            statements = statements_from(migration)
            for statement in statements:
                client.command(statement)
            total += len(statements)
    print(f"Applied {total} ML ClickHouse migration statements across {len(migrations)} files.")


if __name__ == "__main__":
    main()

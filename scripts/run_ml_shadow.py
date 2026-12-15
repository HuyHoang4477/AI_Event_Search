"""Run a bounded Network ML shadow batch against AES ClickHouse data.

Example:
  $env:ML_SHADOW_ENABLED='true'
  uv run --group ml python scripts/run_ml_shadow.py --tenant acme `
    --from 2026-12-04T00:00:00Z --to 2026-12-04T01:00:00Z

Scores are written to soc.soc_ml_shadow_scores only. They do not create alerts
and are not read by Security Agent.
"""

from __future__ import annotations

import argparse
from contextlib import closing
import datetime as dt
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import clickhouse_connect

from app.config import settings
from app.data.pipeline import admin_client
from app.ml.scorer import score_network_shadow, score_t1110_shadow


def parse_time(value: str) -> dt.datetime:
    try:
        result = dt.datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise argparse.ArgumentTypeError("Dùng ISO-8601, ví dụ 2026-12-04T00:00:00Z") from exc
    if result.tzinfo is None:
        raise argparse.ArgumentTypeError("Thời gian phải có timezone, ví dụ Z hoặc +07:00")
    return result.astimezone(dt.timezone.utc)


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tenant", required=True, help="Mã tenant AES")
    parser.add_argument("--from", dest="start", required=True, type=parse_time)
    parser.add_argument("--to", dest="end", required=True, type=parse_time)
    parser.add_argument("--detector", choices=("network", "t1110", "all"), default="network",
                        help="Bộ phát hiện ML shadow cần chạy (mặc định: network)")
    parser.add_argument("--source-system", default=None)
    parser.add_argument("--limit", type=int, default=None,
                        help="Số windows tối đa; mặc định ML_SHADOW_MAX_WINDOWS_PER_RUN")
    args = parser.parse_args()
    if not re.fullmatch(r"[a-z][a-z0-9_-]{0,99}", args.tenant):
        parser.error("tenant không hợp lệ")
    if args.end <= args.start:
        parser.error("--to phải sau --from")
    if args.end - args.start > dt.timedelta(days=7):
        parser.error("Mỗi lần chạy shadow giới hạn tối đa 7 ngày")
    if not settings.ml_shadow_enabled:
        parser.error("Shadow đang tắt. Đặt ML_SHADOW_ENABLED=true cho lần chạy này.")

    ai_user, ai_password = settings.clickhouse_ai_credentials(args.tenant)
    reader = clickhouse_connect.get_client(
        host=settings.clickhouse_host,
        port=settings.clickhouse_port,
        database=settings.clickhouse_database,
        username=ai_user,
        password=ai_password,
        autogenerate_session_id=False,
    )
    with closing(reader), closing(admin_client()) as writer:
        if args.detector == "network":
            result = score_network_shadow(
                args.tenant, args.start, args.end,
                source_system=args.source_system, reader=reader, writer=writer,
                limit=args.limit,
            )
        elif args.detector == "t1110":
            result = score_t1110_shadow(
                args.tenant, args.start, args.end,
                source_system=args.source_system, reader=reader, writer=writer,
                limit=args.limit,
            )
        else:
            result = {
                "network": score_network_shadow(
                    args.tenant, args.start, args.end,
                    source_system=args.source_system, reader=reader, writer=writer,
                    limit=args.limit,
                ),
                "t1110": score_t1110_shadow(
                    args.tenant, args.start, args.end,
                    source_system=args.source_system, reader=reader, writer=writer,
                    limit=args.limit,
                ),
            }
    print(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()

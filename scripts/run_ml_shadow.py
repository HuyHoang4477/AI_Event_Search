"""Run a bounded MITRE ML batch (T1046, T1110, T1078) against AES ClickHouse data.

Example:
  $env:ML_SHADOW_ENABLED='true'
  uv run --group ml python scripts/run_ml_shadow.py --tenant acme `
    --from 2026-12-04T00:00:00Z --to 2026-12-04T01:00:00Z `
    --techniques T1046,T1110,T1078

Scores are written idempotently to `soc.soc_ml_shadow_scores` with guardrails
enforced per technique (T1046: conn>=5, T1110: fails>=3, T1078: success>=1).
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
from app.ml.registry import SUPPORTED_TECHNIQUES
from app.ml.scorer import score_all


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
    parser.add_argument(
        "--techniques",
        default=",".join(SUPPORTED_TECHNIQUES),
        help="Danh sách kỹ thuật MITRE cách nhau bằng dấu phẩy (mặc định: T1046,T1110,T1078)",
    )
    parser.add_argument("--source-system", default=None)
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Số windows tối đa mỗi kỹ thuật; mặc định ML_SHADOW_MAX_WINDOWS_PER_RUN",
    )
    parser.add_argument(
        "--lookback-days",
        type=int,
        default=None,
        help="Số ngày lookback tính baseline (mặc định ML_BASELINE_LOOKBACK_DAYS=7)",
    )
    args = parser.parse_args()
    if not re.fullmatch(r"[a-z][a-z0-9_-]{0,99}", args.tenant):
        parser.error("tenant không hợp lệ")
    if args.end <= args.start:
        parser.error("--to phải sau --from")
    if args.end - args.start > dt.timedelta(days=7):
        parser.error("Mỗi lần chấm ML giới hạn tối đa 7 ngày")
    if not settings.ml_shadow_enabled:
        parser.error("ML đang tắt. Đặt ML_SHADOW_ENABLED=true cho lần chạy này.")

    techs = [t.strip().upper() for t in args.techniques.split(",") if t.strip()]
    unknown = [t for t in techs if t not in SUPPORTED_TECHNIQUES]
    if not techs or unknown:
        parser.error(f"Kỹ thuật không hợp lệ: {unknown or techs}; hỗ trợ: {', '.join(SUPPORTED_TECHNIQUES)}")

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
        result = score_all(
            args.tenant,
            args.start,
            args.end,
            techniques=techs,
            source_system=args.source_system,
            reader=reader,
            writer=writer,
            limit=args.limit,
            lookback_days=args.lookback_days,
        )
    print(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()

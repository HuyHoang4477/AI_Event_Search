"""Ghi lại MỖI lần nạp dữ liệu vào PostgreSQL.

## Vì sao cần file này

Bộ nạp trước đây chạy xong là **quên sạch**: nó đổ 584 sự kiện vào ClickHouse
rồi thoát, không để lại dấu vết nào. Hậu quả là bốn bảng `data_sources`,
`mapping_rules`, `ingest_jobs`, `dq_results` đều RỖNG — dù dữ liệu đã nằm trong
ClickHouse.

Mà mọi màn hình về dữ liệu đều đọc từ bốn bảng đó. Không có gì trong đó thì
giao diện chỉ còn cách bịa số — và đó đúng là lý do trang Dashboard của dự án
này chạy dữ liệu giả suốt.

Nói cách khác: **ClickHouse biết CÓ GÌ, PostgreSQL biết NÓ TỪ ĐÂU RA.** Thiếu
vế sau thì không trả lời được "nguồn này nạp lúc nào, bằng quy tắc phiên bản
mấy, chất lượng ra sao" — ba câu hỏi vận hành cơ bản nhất.

## Nguyên tắc: ghi nhật ký KHÔNG được làm hỏng việc nạp

Mọi hàm ở đây nuốt lỗi và chỉ cảnh báo. Lý do: nạp dữ liệu là việc chính, ghi
nhật ký là việc phụ. PostgreSQL chết mà làm hỏng luôn đường nạp vào ClickHouse
là đánh đổi sai. Nhưng im lặng hoàn toàn cũng sai — nên vẫn in cảnh báo.
"""

from __future__ import annotations

import hashlib
import datetime as dt
import json
from typing import Any

# Cờ để chỉ cảnh báo MỘT lần thay vì mỗi nguồn một lần.
_da_canh_bao = False


def _warn(e: Exception) -> None:
    global _da_canh_bao
    if not _da_canh_bao:
        print(f"   (!) không ghi được nhật ký nạp vào PostgreSQL: "
              f"{type(e).__name__}: {str(e)[:120]}")
        print(f"       Dữ liệu vẫn vào ClickHouse bình thường. "
              f"Chạy `python -m app.db.migrate` nếu chưa tạo bảng.")
        _da_canh_bao = True


def ensure_source(tenant_id: str, source_key: str, display_name: str,
                  fmt: str) -> int | None:
    """Lấy id nguồn, tạo mới nếu chưa có. Trả None nếu không ghi được."""
    try:
        from app.db.engine import connection
        with connection() as conn:
            conn.execute(
                """
                INSERT INTO data_sources
                    (tenant_id, source_key, display_name, format, status)
                VALUES (%s, %s, %s, %s, 'active')
                ON CONFLICT (tenant_id, source_key) DO UPDATE
                    SET display_name = EXCLUDED.display_name,
                        status = 'active'
                """,
                (tenant_id, source_key, display_name[:200], fmt))
            row = conn.execute(
                "SELECT id FROM data_sources "
                "WHERE tenant_id = %s AND source_key = %s",
                (tenant_id, source_key)).fetchone()
        return row["id"] if row else None
    except Exception as e:  # noqa: BLE001
        _warn(e)
        return None


def ensure_rule(source_id: int, yaml_text: str, version: int) -> int | None:
    """Lưu nội dung quy tắc ánh xạ, đánh số phiên bản theo nội dung.

    `yaml_hash` cho phép phát hiện "quy tắc đã đổi" mà không phải so từng dòng
    — và đó là thứ cần để biết có phải nạp lại hay không.
    """
    if source_id is None:
        return None
    h = hashlib.sha256(yaml_text.encode("utf-8")).hexdigest()
    try:
        from app.db.engine import connection
        with connection() as conn:
            row = conn.execute(
                "SELECT id FROM mapping_rules "
                "WHERE source_id = %s AND yaml_hash = %s",
                (source_id, h)).fetchone()
            if row:
                return row["id"]

            # Nội dung mới -> phiên bản mới. Quy tắc cũ chuyển sang
            # 'superseded' để chỉ mục một-quy-tắc-hiệu-lực không bị vi phạm.
            conn.execute(
                "UPDATE mapping_rules SET status = 'superseded' "
                "WHERE source_id = %s AND status = 'approved'", (source_id,))
            row = conn.execute(
                """
                INSERT INTO mapping_rules
                    (source_id, version, yaml_content, yaml_hash, status,
                     proposed_by, note)
                VALUES (%s,
                        coalesce((SELECT max(version) FROM mapping_rules
                                  WHERE source_id = %s), 0) + 1,
                        %s, %s, 'approved', 'user:cli',
                        'nạp bằng dòng lệnh')
                RETURNING id
                """,
                (source_id, source_id, yaml_text, h)).fetchone()
        return row["id"] if row else None
    except Exception as e:  # noqa: BLE001
        _warn(e)
        return None


def start_job(tenant_id: str, source_id: int | None, rule_id: int | None,
              input_path: str, collector_id: int | None = None) -> int | None:
    if source_id is None or rule_id is None:
        return None
    try:
        from app.db.engine import connection
        with connection() as conn:
            row = conn.execute(
                """
                INSERT INTO ingest_jobs
                    (tenant_id, source_id, mapping_rule_id, collector_id, input_path,
                     layer, status)
                VALUES (%s, %s, %s, %s, %s, 'clickhouse', 'running')
                RETURNING id
                """,
                (tenant_id, source_id, rule_id, collector_id, input_path[:500])).fetchone()
        return row["id"] if row else None
    except Exception as e:  # noqa: BLE001
        _warn(e)
        return None


def finish_job(job_id: int | None, *, rows_in: int, rows_out: int,
               rows_unparsed: int, parse_rate: float,
               status: str, error: str = "",
               event_breakdown: dict | None = None) -> None:
    if job_id is None:
        return
    try:
        from app.db.engine import connection
        with connection() as conn:
            conn.execute(
                """
                UPDATE ingest_jobs
                   SET rows_in = %s, rows_out = %s, rows_unparsed = %s,
                       parse_rate = %s, status = %s, error = %s,
                       event_breakdown = coalesce(%s::jsonb, event_breakdown),
                       finished_at = now()
                 WHERE id = %s
                """,
                (rows_in, rows_out, rows_unparsed, round(parse_rate, 4),
                 status, error[:2000],
                 json.dumps(event_breakdown) if event_breakdown is not None else None,
                 job_id))
    except Exception as e:  # noqa: BLE001
        _warn(e)


def save_quality(job_id: int | None, results: list[Any]) -> None:
    """Lưu kết quả kiểm chất lượng.

    Lưu cả phép ĐẠT lẫn phép KHÔNG ĐẠT. Chỉ lưu phép hỏng thì không biết được
    "nguồn này đã qua bao nhiêu phép kiểm" — mà đó mới là câu trả lời cho
    "dữ liệu này tin được không".
    """
    if job_id is None or not results:
        return
    try:
        from app.db.engine import connection
        with connection() as conn:
            for r in results:
                conn.execute(
                    """
                    INSERT INTO dq_results
                        (job_id, check_name, column_name, severity, passed,
                         observed, threshold, detail)
                    VALUES (%s,%s,%s,%s,%s,%s,%s,%s)
                    """,
                    (job_id, r.check, r.column or "", r.severity, r.passed,
                     r.observed, r.threshold, (r.detail or "")[:500]))
    except Exception as e:  # noqa: BLE001
        _warn(e)


def touch_collector(tenant_id: str, source_id: int | None, input_path: str,
                    events: int, last_event_at: dt.datetime | None) -> None:
    """Ghi nhận "nơi gửi log" — ở đây là một file nạp bằng tay.

    Bảng `collectors` sinh ra cho trường hợp một loại log đến từ 50 máy khác
    nhau (mục 2H). Với bản demo thì mỗi file là một nơi gửi, nhưng ghi vào
    ngay từ giờ thì màn hình theo dõi sức khoẻ nguồn log sau này có dữ liệu
    sẵn, không phải sửa lại bộ nạp.
    """
    if source_id is None:
        return
    try:
        from app.db.engine import connection
        with connection() as conn:
            conn.execute(
                """
                INSERT INTO collectors
                    (tenant_id, source_id, collector_key, ingest_method,
                     status, last_event_at, last_seen_at, events_total)
                VALUES (%s, %s, %s, 'file', 'active', %s, now(), %s)
                ON CONFLICT (tenant_id, source_id, collector_key) DO UPDATE
                    SET last_event_at = EXCLUDED.last_event_at,
                        last_seen_at  = now(),
                        events_total  = EXCLUDED.events_total
                """,
                (tenant_id, source_id, input_path[:300], last_event_at,
                 events))
    except Exception as e:  # noqa: BLE001
        _warn(e)


def update_agent_collector(collector_id: int, *, events: int = 0,
                           last_event_at=None) -> None:
    """Cập nhật sức khỏe của collector đã xác thực."""
    try:
        from app.db.engine import connection
        with connection() as conn:
            conn.execute(
                "UPDATE collectors SET last_seen_at = now(), "
                "last_event_at = coalesce(%s, last_event_at), "
                "events_total = events_total + %s, "
                "last_batch_at = now(), last_error = '', last_error_at = NULL "
                "WHERE id = %s AND ingest_method = 'agent'",
                (last_event_at, events, collector_id))
    except Exception as e:  # noqa: BLE001
        _warn(e)

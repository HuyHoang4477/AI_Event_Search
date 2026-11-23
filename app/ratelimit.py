"""Hạn mức gọi AI theo người dùng và theo khách hàng.

Mỗi `POST /api/chat` (lên phiếu) và mỗi lần duyệt (diễn giải + phân tích an
ninh) đều gọi mô hình trả phí. Ba trần, kiểm theo thứ tự:

    người dùng / phút   chặn spam và vòng lặp lỗi phía trình duyệt
    người dùng / ngày   chặn một tài khoản (hoặc phiên bị chiếm) đốt cả ngân sách
    khách hàng / ngày   trần chi phí cho cả tổ chức

Đếm trong PostgreSQL (bảng `auth_throttle` có sẵn) chứ không trong bộ nhớ:
backend production chạy nhiều worker, đếm trong bộ nhớ thì mỗi worker một sổ
riêng và trần thực tế nhân lên theo số worker.

Cửa sổ CỐ ĐỊNH: mốc hết hạn đặt ở lần gọi đầu tiên, gọi tiếp không đẩy lùi.
"""

from __future__ import annotations

from fastapi import HTTPException

from app.config import Settings, settings as default_settings
from app.db.engine import fetch_one


def _hit(bucket: str, window_s: int) -> tuple[int, int]:
    """Tăng bộ đếm; trả (số lần trong cửa sổ, số giây tới khi cửa sổ hết)."""
    row = fetch_one(
        "INSERT INTO auth_throttle(bucket,attempts,expires_at) "
        "VALUES (%s,1,now()+%s*interval '1 second') ON CONFLICT(bucket) "
        "DO UPDATE SET attempts=CASE WHEN auth_throttle.expires_at<now() "
        "THEN 1 ELSE auth_throttle.attempts+1 END, "
        "expires_at=CASE WHEN auth_throttle.expires_at<now() "
        "THEN now()+%s*interval '1 second' ELSE auth_throttle.expires_at END "
        "RETURNING attempts, "
        "GREATEST(1, CEIL(EXTRACT(EPOCH FROM expires_at-now())))::int AS retry",
        (bucket, window_s, window_s))
    return int(row["attempts"]), int(row["retry"])


def _fmt_wait(s: int) -> str:
    if s < 90:
        return f"{s} giây"
    if s < 5400:
        return f"{round(s / 60)} phút"
    return f"{round(s / 3600)} giờ"


def check_llm_quota(user_id: int, tenant_id: str,
                    cfg: Settings | None = None) -> None:
    """Ném 429 (kèm Retry-After) nếu vượt một trong ba trần."""
    cfg = cfg or default_settings
    checks = [
        (f"llm-user-min:{user_id}", 60, cfg.llm_rate_user_per_minute,
         "Bạn đang hỏi quá nhanh"),
        (f"llm-user-day:{user_id}", 86400, cfg.llm_rate_user_per_day,
         "Bạn đã dùng hết lượt hỏi AI hôm nay"),
        (f"llm-tenant-day:{tenant_id}", 86400, cfg.llm_rate_tenant_per_day,
         "Tổ chức của bạn đã dùng hết lượt hỏi AI hôm nay"),
    ]
    for bucket, window, limit, msg in checks:
        n, retry = _hit(bucket, window)
        if n > limit:
            raise HTTPException(
                429,
                f"{msg} (tối đa {limit} lượt). Thử lại sau {_fmt_wait(retry)}. "
                f"Xem log thô bằng bộ lọc ở trang Tra cứu không bị giới hạn.",
                headers={"Retry-After": str(retry)})

"""Kết nối PostgreSQL — pool dùng chung cho cả tiến trình.

## Ghi lại một chẩn đoán SAI, vì bài học nằm ở chỗ sai

Ban đầu pool bị gỡ bỏ với lý do "`psycopg_pool` treo luồng nền trên Windows",
dựa trên hai triệu chứng thật:

    psycopg_pool.PoolTimeout: pool initialization incomplete after 10 sec
    couldn't stop thread 'pool-1-worker-0' within 5.0 seconds

Lý do đó SAI. Pool không treo. Nguyên nhân thật: `localhost` trên Windows phân
giải ra `::1` (IPv6) trước, mà podman chỉ công bố cổng trên IPv4 — nên MỌI lần
mở kết nối đều chờ hết `connect_timeout` rồi mới lùi về IPv4. Đo được:

    127.0.0.1   OK        44 ms
    localhost   OK     10070 ms

Pool đặt `timeout=10`, mỗi kết nối tốn đúng 10 giây, nên pool hết giờ ngay lúc
khởi tạo. Đổi máy chủ thành `127.0.0.1` (xem `app/config.py`) là pool chạy
bình thường: mở hết 46 ms, mỗi truy vấn 5 ms.

Bài học đáng viết vào báo cáo: một triệu chứng ở tầng cao ("thư viện pool
hỏng") có thể là hệ quả của một nguyên nhân ở tầng rất thấp (thứ tự phân giải
tên máy). Đổi thư viện theo triệu chứng thì lỗi vẫn còn nguyên — chỉ là chậm
44 ms mỗi lần thay vì hỏng hẳn.
"""

from __future__ import annotations

import atexit
from contextlib import contextmanager
from typing import Any, Iterator

import psycopg
from psycopg import Connection
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from app.config import settings

_pool: ConnectionPool | None = None


def get_pool() -> ConnectionPool:
    """Mở pool ở lần dùng đầu tiên.

    Mở lười (không mở lúc import) để việc nạp `app.config` không đòi hỏi phải
    có PostgreSQL đang chạy — các test không đụng cơ sở dữ liệu vẫn chạy được.
    """
    global _pool
    if _pool is None:
        _pool = ConnectionPool(
            settings.postgres_dsn,
            min_size=1, max_size=10,
            kwargs={"row_factory": dict_row},
            timeout=10, open=True,
        )
        atexit.register(close_pool)
    return _pool


@contextmanager
def connection() -> Iterator[Connection]:
    """Một kết nối trong giao dịch. Tự commit khi thoát, rollback khi lỗi.

    Đây là thứ PostgreSQL cho mà SQLite không cho, và là lý do chọn nó: luồng
    chờ duyệt ghi trạng thái sau MỖI bước trong khi frontend hỏi lại mỗi giây
    và tác vụ nền đang chạy truy vấn — đúng tình huống SQLite báo
    `database is locked`.
    """
    with get_pool().connection() as conn:
        yield conn


def fetch_all(sql: str, params: Any = None) -> list[dict]:
    with connection() as conn:
        return conn.execute(sql, params).fetchall()


def fetch_one(sql: str, params: Any = None) -> dict | None:
    with connection() as conn:
        return conn.execute(sql, params).fetchone()


def execute(sql: str, params: Any = None) -> int:
    with connection() as conn:
        return conn.execute(sql, params).rowcount


def ping() -> bool:
    try:
        with connection() as conn:
            conn.execute("SELECT 1")
        return True
    except (psycopg.Error, Exception):  # noqa: BLE001 — pool cũng ném lỗi riêng
        return False


def close_pool() -> None:
    global _pool
    if _pool is not None:
        _pool.close()
        _pool = None

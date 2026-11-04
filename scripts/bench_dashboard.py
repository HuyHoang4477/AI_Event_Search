"""Đo trang Tổng quan: số truy vấn ClickHouse, thời gian, và an toàn đa luồng.

    PYTHONPATH=. uv run python scripts/bench_dashboard.py [--hours 24 720] [--runs 5]

Gọi thẳng các hàm route (bỏ qua HTTP và đăng nhập). Hai chế độ:
  tuần tự   : 6 lời gọi lần lượt  -> thời gian "cộng dồn"
  song song : 6 lời gọi cùng lúc  -> giống trình duyệt thật, và lộ lỗi dùng
              chung client ClickHouse giữa các luồng nếu có.
"""
from __future__ import annotations

import argparse
import statistics as st
import threading
import time
from concurrent.futures import ThreadPoolExecutor

from app.api import routes_dashboard as d
from app.api.deps import CurrentUser
from app.query import executor

U = CurrentUser(user_id=1, tenant_id="acme", email="bench@local", role="admin")
_lock = threading.Lock()
STATS = {"queries": 0, "q_ms": 0.0}
_orig = executor._run


def _counting(*a, **kw):
    t = time.perf_counter()
    try:
        return _orig(*a, **kw)
    finally:
        with _lock:
            STATS["queries"] += 1
            STATS["q_ms"] += (time.perf_counter() - t) * 1000


executor._run = _counting


def calls(h):
    return [
        ("summary", lambda: d.summary(h, U)),
        ("timeline", lambda: d.timeline("1d" if h > 168 else "1h", h, U)),
        ("dist:category", lambda: d.distribution("event_category", h, U)),
        ("dist:outcome", lambda: d.distribution("event_outcome", h, U)),
        ("top:source_ip", lambda: d.top("source_ip", 8, h, U)),
        ("recent", lambda: d.recent(8, U)),
    ]


def timed(fn):
    t = time.perf_counter()
    try:
        fn()
        return (time.perf_counter() - t) * 1000, None
    except Exception as e:  # noqa: BLE001
        return (time.perf_counter() - t) * 1000, f"{type(e).__name__}: {str(e)[:110]}"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--hours", type=int, nargs="+", default=[24, 720])
    ap.add_argument("--runs", type=int, default=5)
    a = ap.parse_args()
    timed(calls(24)[0][1])  # làm nóng kết nối
    for h in a.hours:
        print(f"\n=== cửa sổ {h} giờ ===")
        per: dict[str, list[float]] = {}
        seq = []
        for _ in range(a.runs):
            t = time.perf_counter()
            for name, fn in calls(h):
                ms, err = timed(fn)
                per.setdefault(name, []).append(ms)
                if err:
                    print("  LỖI", name, err)
            seq.append((time.perf_counter() - t) * 1000)
        for n, v in per.items():
            print(f"  {n:<15} p50 {st.median(v):7.0f} ms")
        STATS.update(queries=0, q_ms=0.0)
        par, errs = [], []
        for _ in range(a.runs):
            t = time.perf_counter()
            with ThreadPoolExecutor(6) as ex:
                res = list(ex.map(lambda c: timed(c[1]), calls(h)))
            par.append((time.perf_counter() - t) * 1000)
            errs += [e for _, e in res if e]
        d._ov_cache.clear(); executor.invalidate_now_cache()
        STATS.update(queries=0, q_ms=0.0)
        ov = []
        for _ in range(a.runs):
            d._ov_cache.clear(); executor.invalidate_now_cache()
            t = time.perf_counter(); d.overview(h, "source_ip", U)
            ov.append((time.perf_counter() - t) * 1000)
        print(f"  OVERVIEW  1 lời gọi (không đệm): p50 {st.median(ov):7.0f} ms "
              f"| truy vấn/lần ≈ {STATS['queries'] / a.runs:.0f}")
        t = time.perf_counter(); d.overview(h, "source_ip", U)
        print(f"  OVERVIEW  có đệm: {(time.perf_counter() - t) * 1000:.1f} ms")
        STATS.update(queries=0, q_ms=0.0)
        print(f"  TUẦN TỰ   6 lời gọi: p50 {st.median(seq):7.0f} ms")
        print(f"  SONG SONG 6 lời gọi: p50 {st.median(par):7.0f} ms "
              f"| truy vấn/lần mở ≈ {STATS['queries'] / a.runs:.0f}")
        if errs:
            print(f"  !! {len(errs)} lỗi khi song song, ví dụ: {errs[0]}")
        else:
            print("  song song: không lỗi")


if __name__ == "__main__":
    main()

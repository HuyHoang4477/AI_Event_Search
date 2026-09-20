"""Đóng dấu xuất xứ lên mỗi file kết quả đánh giá.

VÌ SAO CẦN: ba bộ đánh giá đều ghi kết quả ra JSON, nhưng không file nào ghi
**mô hình nào sinh ra con số đó**. Hậu quả cụ thể, không phải lý thuyết:

- Không so sánh được hai nhà cung cấp — mà đó đúng là bằng chứng cho tuyên bố
  "thay được bất kỳ AI nào". Hai file kết quả trông giống hệt nhau.
- So nhầm táo với cam: chạy `--no-rag` hôm nay bằng mô hình khác hôm qua thì
  chênh lệch đo được là chênh lệch **mô hình**, không phải chênh lệch RAG. Và
  không có cách nào phát hiện ra điều đó sau khi chạy xong.
- Số trong báo cáo không truy ngược được về cấu hình đã sinh ra nó.

Một con số đánh giá mà không biết nó đến từ đâu thì không dùng được trong báo
cáo khoa học. Đây là phần rẻ nhất của tính tái lập: bốn trường.
"""

from __future__ import annotations

import datetime as dt
import json
import pathlib
import subprocess
from typing import Any


def _commit() -> str:
    """Mã commit lúc chạy — để đối chiếu số với đúng phiên bản mã nguồn."""
    try:
        r = subprocess.run(["git", "rev-parse", "--short", "HEAD"],
                           capture_output=True, text=True, timeout=5,
                           cwd=pathlib.Path(__file__).resolve().parents[1])
        sha = r.stdout.strip()
        if not sha:
            return ""
        dirty = subprocess.run(["git", "status", "--porcelain"],
                               capture_output=True, text=True, timeout=5,
                               cwd=pathlib.Path(__file__).resolve().parents[1])
        return sha + ("+sửa" if dirty.stdout.strip() else "")
    except Exception:  # noqa: BLE001
        return ""


def stamp(dung_llm: bool = True) -> dict[str, Any]:
    """Khối xuất xứ gắn vào mọi file kết quả.

    `dung_llm=False` cho những lần chạy KHÔNG gọi mô hình (chỉ ngưỡng, tự kiểm
    thước đo). Ghi rõ `provider: null` chứ không bỏ trống — "không dùng mô
    hình" là một thông tin, còn thiếu trường thì là một khoảng trống.
    """
    xx: dict[str, Any] = {
        "ran_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "commit": _commit(),
        "provider": None,
        "model": None,
    }
    if dung_llm:
        try:
            from app.config import settings
            xx["provider"] = settings.llm_provider
            xx["model"] = settings.llm_model
        except Exception:  # noqa: BLE001
            pass
    return xx


def ghi(out: pathlib.Path, payload: dict[str, Any],
        dung_llm: bool = True) -> None:
    """Ghi file kết quả kèm xuất xứ. Mọi bộ đánh giá đi qua đây."""
    out.parent.mkdir(parents=True, exist_ok=True)
    data = {**stamp(dung_llm), **payload}
    out.write_text(json.dumps(data, ensure_ascii=False, indent=1),
                   encoding="utf-8")


def mo_ta(d: dict[str, Any]) -> str:
    """Một dòng mô tả xuất xứ, để in ra bảng trong báo cáo."""
    if not isinstance(d, dict):
        return "không rõ"
    # Phân biệt BA trạng thái, không phải hai. Gộp "chưa ghi" vào "không dùng
    # mô hình" là biến một khoảng trống thành một khẳng định — đúng cái lỗi mà
    # module này sinh ra để chống.
    if "provider" not in d:
        return "KHÔNG GHI XUẤT XỨ (file chạy trước khi có dấu) — chạy lại để có số dùng được"
    model = d.get("model")
    prov = d.get("provider")
    ai = f"{prov}/{model}" if model else "không dùng mô hình"
    ngay = (d.get("ran_at") or "")[:10]
    commit = d.get("commit") or ""
    return " · ".join(x for x in (ai, ngay, commit) if x) or "không rõ"

"""Hạn mức gọi AI: theo phút, theo ngày, theo khách hàng — trả 429 + Retry-After."""
import pytest
from fastapi import HTTPException

from app import ratelimit
from app.config import Settings


@pytest.fixture
def counter(monkeypatch):
    """Giả bảng auth_throttle trong bộ nhớ: cửa sổ cố định, không cần PostgreSQL."""
    store: dict[str, int] = {}

    def hit(bucket, window_s):
        store[bucket] = store.get(bucket, 0) + 1
        return store[bucket], window_s

    monkeypatch.setattr(ratelimit, "_hit", hit)
    return store


CFG = Settings(llm_rate_user_per_minute=3, llm_rate_user_per_day=5,
               llm_rate_tenant_per_day=7)


def test_qua_nhanh_trong_mot_phut_bi_chan(counter):
    for _ in range(3):
        ratelimit.check_llm_quota(1, "acme", CFG)
    with pytest.raises(HTTPException) as e:
        ratelimit.check_llm_quota(1, "acme", CFG)
    assert e.value.status_code == 429
    assert e.value.headers["Retry-After"] == "60"
    assert "quá nhanh" in e.value.detail


def test_het_luot_trong_ngay(counter):
    counter["llm-user-day:1"] = 5
    with pytest.raises(HTTPException) as e:
        ratelimit.check_llm_quota(1, "acme", CFG)
    assert "hôm nay" in e.value.detail and e.value.headers["Retry-After"] == "86400"


def test_tran_chung_cua_ca_to_chuc(counter):
    counter["llm-tenant-day:acme"] = 7
    with pytest.raises(HTTPException) as e:
        ratelimit.check_llm_quota(2, "acme", CFG)   # người dùng KHÁC cùng tổ chức
    assert "Tổ chức" in e.value.detail


def test_nguoi_dung_va_to_chuc_khac_khong_anh_huong_nhau(counter):
    for _ in range(3):
        ratelimit.check_llm_quota(1, "acme", CFG)
    ratelimit.check_llm_quota(2, "acme", CFG)      # người khác vẫn hỏi được
    counter["llm-tenant-day:acme"] = 99
    ratelimit.check_llm_quota(3, "globex", CFG)    # tổ chức khác vẫn hỏi được


def test_chat_va_duyet_deu_tinh_han_muc():
    import inspect
    from app.api import routes_chat
    assert "check_llm_quota" in inspect.getsource(routes_chat.chat)
    src = inspect.getsource(routes_chat.approve_run)
    # Kiểm hạn mức SAU 404/409: bấm nhầm lượt không hợp lệ không bị trừ lượt.
    assert src.index("check_llm_quota") > src.index("409")

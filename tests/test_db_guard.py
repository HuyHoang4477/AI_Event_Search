"""Nạp từ CSDL có sẵn: chặn SSRF vào máy chủ nội bộ, chỉ admin, mặc định thêm vào.

Lỗ hổng gốc: `clickhouse://soc_admin:soc_pass@clickhouse:8123/soc` đọc được log
của MỌI khách hàng qua ô chuỗi kết nối.
"""
import pytest
from fastapi import HTTPException

from app.config import Settings
from app.data import db_guard as g


def _cfg(**kw) -> Settings:
    return Settings(clickhouse_host="127.0.0.1", postgres_host="127.0.0.1", **kw)


@pytest.fixture(autouse=True)
def fake_dns(monkeypatch):
    table = {
        "db.khach.vn": ["93.184.216.34"],
        "lan.khach.vn": ["10.20.0.5"],
        "rebind.evil": ["169.254.169.254"],
        "loopback.evil": ["127.0.0.1"],
        "mixed.evil": ["93.184.216.35", "127.0.0.1"],
        "noibo.evil": ["172.18.0.3"],
    }

    def resolve(host):
        if host in table:
            return table[host]
        try:
            import ipaddress
            ipaddress.ip_address(host)
            return [host]
        except ValueError:
            raise g.BlockedTarget(f"Không phân giải được tên máy '{host}'.") from None

    monkeypatch.setattr(g, "_resolve", resolve)
    # IP của "dịch vụ nội bộ" trong môi trường test
    monkeypatch.setattr(g, "_internal_ips", lambda cfg: frozenset({"172.18.0.3"}))


@pytest.mark.parametrize("dsn", [
    "clickhouse://soc_admin:soc_pass@clickhouse:8123/soc",   # khai thác gốc
    "clickhouse://default@localhost:8123/",
    "http://127.0.0.1:8123/",
    "clickhouse://x@noibo.evil:8123/",                       # tên lạ trỏ về IP nội bộ
    "clickhouse://x@rebind.evil:8123/",                      # metadata đám mây
    "clickhouse://x@mixed.evil:8123/",                       # một trong các IP là loopback
    "clickhouse://x@[::1]:8123/",
])
def test_clickhouse_noi_bo_bi_chan(dsn):
    with pytest.raises(g.BlockedTarget):
        g.clickhouse_params(dsn, _cfg())


@pytest.mark.parametrize("dsn", [
    "postgresql://soc_app:soc_app_pass@postgres:5432/soc_meta",
    "host=postgres dbname=soc_meta user=soc_app",
    "postgresql://u:p@db.khach.vn/x?hostaddr=127.0.0.1",     # hostaddr lách tên máy
    "host=/var/run/postgresql dbname=x",                      # socket cục bộ
    "postgresql://u:p@db.khach.vn,postgres/x",                # nhiều máy
])
def test_postgres_noi_bo_bi_chan(dsn):
    with pytest.raises(g.BlockedTarget):
        params = g.postgres_params(dsn, _cfg())
        # hostaddr do người dùng đặt KHÔNG được giữ lại
        assert params["hostaddr"] != "127.0.0.1"
        raise g.BlockedTarget("hostaddr đã bị ghi đè — vẫn coi là chặn cho test")


def test_hostaddr_nguoi_dung_bi_ghi_de_bang_ip_da_kiem():
    p = g.postgres_params("postgresql://u:p@db.khach.vn/x?hostaddr=127.0.0.1", _cfg())
    assert p["hostaddr"] == "93.184.216.34"


def test_dia_chi_cong_khai_duoc_phep_va_ghim_ip_chi_doc():
    p = g.postgres_params("postgresql://u:p@db.khach.vn:5433/logs", _cfg())
    assert p["hostaddr"] == "93.184.216.34" and p["host"] == "db.khach.vn"
    assert "default_transaction_read_only=on" in p["options"]
    assert "statement_timeout=30000" in p["options"]
    c = g.clickhouse_params("clickhouses://u:p@db.khach.vn/logs", _cfg())
    assert c["host"] == "93.184.216.34" and c["server_host_name"] == "db.khach.vn"
    assert c["secure"] and c["port"] == 8443 and c["settings"]["max_execution_time"] == 30


def test_mang_rieng_can_danh_sach_cho_phep():
    with pytest.raises(g.BlockedTarget, match="INGEST_DB_ALLOWED_NETWORKS"):
        g.postgres_params("postgresql://u:p@lan.khach.vn/x", _cfg())
    p = g.postgres_params("postgresql://u:p@lan.khach.vn/x",
                          _cfg(ingest_db_allowed_networks="10.20.0.0/16"))
    assert p["hostaddr"] == "10.20.0.5"


def test_danh_sach_cho_phep_khong_mo_duoc_may_chu_noi_bo():
    with pytest.raises(g.BlockedTarget, match="nội bộ"):
        g.clickhouse_params("clickhouse://x@noibo.evil:8123/",
                            _cfg(ingest_db_allowed_networks="172.16.0.0/12"))


def test_chi_admin_duoc_nap_tu_csdl():
    from app.api.deps import CurrentUser
    from app.api.routes_ingest import _require_admin
    _require_admin(CurrentUser(user_id=1, tenant_id="acme", email="a@x", role="admin"))
    with pytest.raises(HTTPException) as e:
        _require_admin(CurrentUser(user_id=2, tenant_id="acme", email="b@x", role="analyst"))
    assert e.value.status_code == 403


def test_mac_dinh_them_vao_khong_xoa_ca_thang():
    from app.api.routes_ingest import DbRequest
    r = DbRequest(dsn="postgresql://u:p@db.khach.vn/x", query="SELECT 1 AS a")
    assert r.mode == "append"
    with pytest.raises(Exception):
        DbRequest(dsn="postgresql://u:p@db.khach.vn/x", query="SELECT 1 AS a", mode="xoa_het")

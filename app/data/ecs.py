"""Lớp tên ECS: cột nội bộ -> tên trường Elastic Common Schema.

Bộ cột chung (schema.py) đúng ECS về KHÁI NIỆM nhưng đặt tên kiểu `source_ip`.
Analyst quen ECS, rule Sigma, truy vấn copy từ Elastic đều dùng `source.ip`,
`user.name`, `event.category`. File này là nơi DUY NHẤT khai báo quan hệ đó và
sinh ra:

  - view `soc.ecs_events` (database/clickhouse/07_ecs_view.sql)
  - bảng tra cho API / tài liệu (`GET /api/mapping/ecs`)

    python -m app.data.ecs --sql --out database/clickhouse/07_ecs_view.sql

Ba loại dòng:
  ecs     tên chính thức của ECS 8.x
  custom  khái niệm KHÔNG có trong ECS -> đặt dưới tiền tố `soc.*` (ECS khuyến
          nghị trường tự định nghĩa nằm ngoài không gian tên ECS)
  derived ECS tính từ nhiều cột (related.ip, event.duration nano giây)

Không sửa bảng gốc, không nhân đôi dữ liệu: view thường của ClickHouse chỉ là
câu SELECT được thay vào lúc truy vấn. View để SQL SECURITY INVOKER (mặc định),
nên ROW POLICY của từng khách hàng vẫn áp dụng — xem 05_grants.sql.
"""

from __future__ import annotations

from dataclasses import dataclass

ECS_VERSION = "8.11.0"


@dataclass(frozen=True, slots=True)
class EcsField:
    name: str            # tên ECS (có dấu chấm)
    expr: str            # biểu thức SQL trên soc.soc_unified_events
    kind: str            # ecs | custom | derived
    note: str = ""

    @property
    def columns(self) -> list[str]:
        """Cột nội bộ mà biểu thức dùng tới (để kiểm tra chúng tồn tại)."""
        import re
        return [c for c in re.findall(r"\b[a-z][a-z0-9_]*\b", self.expr)
                if c in _internal_names()]


def _internal_names() -> set[str]:
    from app.data.schema import BY_NAME
    return set(BY_NAME)


def _e(name, expr=None, note=""):
    return EcsField(name, expr or name.replace(".", "_"), "ecs", note)


def _c(name, expr, note=""):
    return EcsField(name, expr, "custom", note)


def _d(name, expr, note=""):
    return EcsField(name, expr, "derived", note)


# Chuỗi rỗng trong bảng gốc nghĩa là "nguồn không có khái niệm này" — trong ECS
# trường đó đơn giản là không có, nên đổi '' thành NULL cho đúng ngữ nghĩa.
def _s(col: str) -> str:
    return f"nullIf({col}, '')"


FIELDS: tuple[EcsField, ...] = (
    # ── Thời gian, sự kiện ───────────────────────────────────────────────
    _e("@timestamp", "timestamp"),
    _e("event.end", "event_end"),
    _e("event.id", "event_id"),
    # ECS event.kind chỉ nhận alert|event|metric|state|… — KHÔNG có "flow".
    # Bảng nội bộ giữ "flow" (dashboard, AI đang dùng); ở lớp ECS thì luồng
    # mạng là event.kind=event + event.category=network.
    _d("event.kind", "nullIf(if(event_kind = 'flow', 'event', event_kind), '')",
       "nội bộ 'flow' -> ECS 'event'"),
    _e("event.category", _s("event_category")),
    _e("event.action", _s("event_action")),
    _e("event.outcome", _s("event_outcome")),
    _e("event.code", _s("event_code")),
    _e("event.dataset", "source_system", "nguồn log (mã nguồn khi nạp)"),
    _e("event.reason", _s("auth_failure_reason")),
    _e("event.ingested", "ingested_at"),
    _d("event.duration",
       "if(network_duration IS NULL, NULL, toInt64(network_duration * 1e9))",
       "ECS tính bằng NANO giây; bảng gốc lưu giây"),
    _e("organization.id", "tenant_id"),
    _e("ecs.version", f"'{ECS_VERSION}'"),

    # ── Thiết bị ghi log ─────────────────────────────────────────────────
    _e("observer.vendor", _s("observer_vendor")),
    _e("observer.product", _s("observer_product")),
    _e("observer.type", _s("observer_type")),
    _e("observer.hostname", _s("observer_host")),
    _e("agent.id", _s("agent_id")),

    # ── Mạng ─────────────────────────────────────────────────────────────
    # source_address/destination_address: chữ, gồm cả IPv6 — đầy đủ cho cả dữ
    # liệu nạp trước B12 (khi source_ip còn là IPv4 và IPv6 ra NULL).
    _e("source.ip", _s("source_address"), "gồm cả IPv6"),
    _e("source.port", "source_port"),
    _e("source.bytes", "source_bytes"),
    _e("source.packets", "source_packets"),
    _e("source.geo.country_iso_code", _s("enrich_geo_country_iso")),
    _e("destination.ip", _s("destination_address"), "gồm cả IPv6"),
    _e("destination.port", "destination_port"),
    _e("destination.bytes", "destination_bytes"),
    _e("destination.packets", "destination_packets"),
    _e("network.transport", _s("network_transport")),
    _e("network.protocol", _s("network_protocol")),
    _e("network.direction", _s("network_direction")),
    _e("dns.question.name", _s("dns_question_name")),
    _e("tls.client.server_name", _s("tls_server_name")),

    # ── Máy, tài khoản ───────────────────────────────────────────────────
    _e("host.name", _s("host_name")),
    _e("user.name", _s("user_name")),
    _e("user.domain", _s("user_domain")),
    _e("user.target.name", _s("user_target_name"), "tài khoản BỊ tác động (4720, 4732…)"),

    # ── Tiến trình, file ─────────────────────────────────────────────────
    _e("process.name", _s("process_name")),
    _e("process.command_line", _s("process_command_line")),
    _e("process.pid", "process_pid"),
    _e("process.parent.name", _s("process_parent_name")),
    _e("process.parent.pid", "process_parent_pid"),
    _e("file.path", _s("file_path")),
    _e("file.hash.sha256", _s("file_hash_sha256")),
    _e("registry.path", _s("registry_path")),

    # ── Đám mây ──────────────────────────────────────────────────────────
    _e("cloud.account.id", _s("cloud_account_id")),
    _e("cloud.region", _s("cloud_region")),

    # ── Web ──────────────────────────────────────────────────────────────
    _e("http.request.method", _s("http_method")),
    _e("http.response.status_code", "http_response_status_code"),
    # url_path có thể là đường dẫn hoặc cả URL tuỳ nguồn -> url.original là
    # trường ECS dành cho "URL như nguồn ghi".
    _e("url.original", _s("url_path")),
    _e("url.domain", _s("url_domain")),
    _e("url.query", _s("url_query")),
    _e("user_agent.original", _s("user_agent")),

    # ── Phát hiện ────────────────────────────────────────────────────────
    _e("rule.name", _s("rule_name")),
    _e("message", _s("message")),
    _e("labels", "extra_fields", "trường riêng của nguồn (extra_fields)"),

    # ── Gom để xoay trục điều tra (ECS related.*) ────────────────────────
    _d("related.ip",
       "arrayFilter(x -> x != '', [source_address, destination_address])",
       "mọi IP trong sự kiện — tìm một IP ở bất kỳ vai trò nào"),
    _d("related.user", "arrayFilter(x -> x != '', [user_name, user_target_name])"),
    _d("related.hosts", "arrayFilter(x -> x != '', [host_name, observer_host])"),
    _d("related.hash", "arrayFilter(x -> x != '', [file_hash_sha256])"),

    # ── Không có trong ECS -> tiền tố soc.* ──────────────────────────────
    _c("soc.logon_type", _s("logon_type"),
       "Windows LogonType (2/3/10…) — ECS không có; Winlogbeat dùng winlog.logon.type"),
    _c("soc.auth_package", _s("auth_package"), "NTLM / Kerberos / Negotiate"),
    _c("soc.connection_state", _s("network_connection_state"),
       "Zeek conn_state (S0, REJ…) — ECS không có"),
    _c("soc.rule_severity", _s("rule_severity"),
       "mức chữ (critical…informational); ECS event.severity là số, không thống nhất thang"),
    _c("soc.source_ip_typed", "source_ip",
       "cột IP có kiểu (IPv6, IPv4 ở dạng ::ffff:) — có chỉ mục, nhanh khi lọc"),
    _c("soc.destination_ip_typed", "destination_ip"),
)

BY_ECS = {f.name: f for f in FIELDS}


def view_sql() -> str:
    cols = ",\n".join(f"    {f.expr} AS `{f.name}`" for f in FIELDS)
    return f"""\
-- SINH TỰ ĐỘNG từ app/data/ecs.py — đừng sửa tay. Sửa ecs.py rồi chạy:
--   python -m app.data.ecs --sql --out database/clickhouse/07_ecs_view.sql
--
-- Truy vấn bằng tên trường ECS (Elastic Common Schema {ECS_VERSION}):
--   SELECT `source.ip`, count() FROM soc.ecs_events
--   WHERE `event.category` = 'authentication' AND `event.outcome` = 'failure'
--   GROUP BY `source.ip` ORDER BY count() DESC
--
-- View thường, SQL SECURITY INVOKER (mặc định): ROW POLICY của từng khách
-- hàng trên soc_unified_events vẫn áp dụng. KHÔNG đổi sang DEFINER — DEFINER
-- vô hiệu hoá row policy (đã kiểm chứng, xem 05_grants.sql).

CREATE OR REPLACE VIEW soc.ecs_events AS
SELECT
{cols}
FROM soc.soc_unified_events;

-- Con người (analyst) truy vấn bằng tên ECS. AI vẫn dùng bộ cột nội bộ có
-- danh mục + guardrail, nên KHÔNG cấp cho tenant_ai_role.
GRANT SELECT ON soc.ecs_events TO tenant_explorer_role;
"""


def table() -> list[dict]:
    return [{"ecs": f.name, "kind": f.kind, "columns": f.columns, "note": f.note}
            for f in FIELDS]


def validate() -> None:
    names = [f.name for f in FIELDS]
    dupes = {n for n in names if names.count(n) > 1}
    assert not dupes, f"tên ECS bị trùng: {dupes}"
    for f in FIELDS:
        if f.kind == "custom":
            assert f.name.startswith("soc."), f"trường tự định nghĩa phải có tiền tố soc.: {f.name}"
        if f.expr.startswith("'"):
            continue
        assert f.columns, f"{f.name}: biểu thức không dùng cột nội bộ nào ({f.expr})"


if __name__ == "__main__":
    import argparse
    import pathlib

    ap = argparse.ArgumentParser()
    ap.add_argument("--sql", action="store_true")
    ap.add_argument("--out")
    a = ap.parse_args()
    validate()
    if a.sql:
        text = view_sql()
        if a.out:
            pathlib.Path(a.out).write_text(text, encoding="utf-8")
            print(f"Đã ghi {a.out} ({len(FIELDS)} trường ECS)")
        else:
            print(text)

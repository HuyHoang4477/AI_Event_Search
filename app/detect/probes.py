"""Phép kiểm tra phát hiện — SQL viết sẵn, KHÔNG do AI sinh (mục 9.3 của kế hoạch).

Đây là quyết định thiết kế quan trọng nhất của Security Agent: nó **chọn** từ
một thư viện phép kiểm tra có sẵn, không bao giờ tự viết SQL.

Bốn hệ quả:

  1. Miễn kiểm duyệt theo thiết kế — người viết là ta, chúng chỉ-tổng-hợp, và
     có test.
  2. Độ trễ dự đoán được: ba truy vấn cố định, không phải N vòng gọi AI.
  3. Quan trọng nhất: tác tử **suy luận trên số thật thay vì bịa số**.
  4. Ngưỡng nằm trong signatures.yaml nên chỉnh được và trích dẫn được.
"""

from __future__ import annotations

import pathlib
from collections.abc import Sequence
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Any

import yaml

from app.query.executor import QueryError, run_aggregate
from app.query.results import AggregateResult

SIG_PATH = pathlib.Path(__file__).with_name("signatures.yaml")


@lru_cache
def signatures() -> dict[str, Any]:
    return yaml.safe_load(SIG_PATH.read_text(encoding="utf-8"))


@dataclass
class ProbeResult:
    technique_id: str
    name: str
    tactic: str
    triggered: bool
    result: AggregateResult | None
    thresholds: dict[str, Any] = field(default_factory=dict)
    signature: str = ""
    error: str = ""

    @property
    def row_count(self) -> int:
        return self.result.row_count if self.result else 0


def _src(sources: list[str] | None) -> str:
    """Lọc theo nguồn người dùng chọn. Rỗng = mọi nguồn.

    Hỏi về log tường lửa mà phép kiểm tra chạy trên cả log SSH/web thì kết
    luận an ninh nói về chuyện khác hẳn câu hỏi.
    """
    if not sources:
        return ""
    lit = ", ".join("'" + s.replace("\\", "\\\\").replace("'", "\\'") + "'"
                    for s in sorted(set(sources)))
    return f" AND source_system IN ({lit})"


def _win(t0, t1) -> tuple[str, str]:
    # Views v_scan_1m / v_auth_1m use 1-minute floored buckets (toStartOfMinute).
    # Floor t0 to the start of its minute so short windows never miss their first bucket.
    t0_floor = t0.replace(second=0, microsecond=0)
    return (t0_floor.strftime("%Y-%m-%d %H:%M:%S"), t1.strftime("%Y-%m-%d %H:%M:%S"))


# ══════════════════════════════════════════════════════════════════════
# T1046 — rà quét dịch vụ mạng
# ══════════════════════════════════════════════════════════════════════

def probe_t1046(tenant: str, t0, t1, sources: list[str] | None = None,
                **kw) -> ProbeResult:
    s = signatures()["T1046"]
    lo, hi = _win(t0, t1)
    sql = f"""
SELECT source_ip,   -- view v_*_1m DA doi sang chuoi, khong goi IPv4NumToString lan nua
       sum(distinct_dst_ports)                       AS cong_dich_khac_nhau,
       sum(distinct_url_paths)                       AS duong_dan_khac_nhau,
       sum(distinct_dst_hosts)                       AS may_dich_khac_nhau,
       sum(event_count)                              AS so_su_kien,
       sum(unanswered)                               AS khong_hoi_dap,
       sum(http_404_count)                           AS so_404,
       round(sum(unanswered) / sum(event_count), 3)  AS ti_le_khong_hoi_dap,
       round(sum(http_404_count) / sum(event_count), 3) AS ti_le_404,
       round(avg(avg_src_bytes), 0)                  AS byte_gui_trung_binh,
       min(bucket) AS bat_dau, max(bucket) AS ket_thuc
FROM soc.v_scan_1m
WHERE bucket BETWEEN '{lo}' AND '{hi}' AND tenant_id = '{tenant}'{_src(sources)}
GROUP BY source_ip
HAVING so_su_kien >= {s['min_events']}
   AND (cong_dich_khac_nhau >= {s['min_distinct_dst_ports']}
        OR duong_dan_khac_nhau >= {s['min_distinct_url_paths']}
        OR ti_le_404 >= {s['min_404_ratio']})
ORDER BY (cong_dich_khac_nhau + duong_dan_khac_nhau) DESC
LIMIT 20"""
    return _run("T1046", s, sql, tenant,
                "Một IP chạm tới nhiều cổng đích hoặc nhiều đường dẫn URL khác "
                "nhau, gói tin gửi đi nhỏ, phần lớn không được hồi đáp. Máy quét "
                "gõ nhiều cửa và không được trả lời; client thật nhận byte về.",
                **kw)


# ══════════════════════════════════════════════════════════════════════
# T1110 — dò mật khẩu  (và T1110.003 rải mật khẩu)
# ══════════════════════════════════════════════════════════════════════

def probe_t1110(tenant: str, t0, t1, sources: list[str] | None = None,
                **kw) -> ProbeResult:
    s = signatures()["T1110"]
    lo, hi = _win(t0, t1)
    sql = f"""
SELECT source_ip,   -- view v_*_1m DA doi sang chuoi
       host_name                           AS may_dich,
       service                             AS dich_vu,
       sum(failures)                       AS so_lan_hong,
       sum(successes)                      AS so_lan_thanh_cong,
       max(distinct_users)                 AS so_tai_khoan,
       sum(unknown_user_failures)          AS user_khong_ton_tai,
       sum(bad_password_failures)          AS sai_mat_khau,
       arrayDistinct(arrayFlatten(groupArray(failed_users)))  AS tai_khoan_bi_do,
       arrayDistinct(arrayFlatten(groupArray(success_users))) AS tai_khoan_vao_duoc,
       min(bucket) AS bat_dau, max(bucket) AS ket_thuc
FROM soc.v_auth_1m
WHERE bucket BETWEEN '{lo}' AND '{hi}' AND tenant_id = '{tenant}'{_src(sources)}
GROUP BY source_ip, may_dich, dich_vu
-- HAI chữ ký, không phải một. Đây là lỗi đã vấp: ban đầu chỉ có vế thứ nhất,
-- và nó BỎ SÓT hoàn toàn rải mật khẩu.
--   Dò mật khẩu thường : NHIỀU lần thử trên MỘT tài khoản
--   Rải mật khẩu       : ÍT lần thử trên NHIỀU tài khoản  <- cố ý "chậm và thấp"
-- Đặt ngưỡng trên tổng số lần hỏng là sai hình dạng với vế thứ hai.
HAVING so_lan_hong >= {s['min_failures']}
    OR (so_tai_khoan >= {s['spray_distinct_users']}
        AND so_lan_hong >= {s['spray_min_failures']}
        AND user_khong_ton_tai >= so_lan_hong * {s['spray_unknown_user_ratio']})
ORDER BY so_lan_hong DESC
LIMIT 20"""
    return _run("T1110", s, sql, tenant,
                f"Từ {s['min_failures']} lần xác thực thất bại trở lên từ một "
                f"nguồn. so_tai_khoan = 1 là dò mật khẩu thường; từ "
                f"{s['spray_distinct_users']} tài khoản trở lên kèm nhiều lỗi "
                f"'user không tồn tại' là RẢI MẬT KHẨU (T1110.003).",
                **kw)


# ══════════════════════════════════════════════════════════════════════
# T1078 — tài khoản hợp lệ bị chiếm
# ══════════════════════════════════════════════════════════════════════

def probe_t1078(tenant: str, t0, t1, sources: list[str] | None = None,
                **kw) -> ProbeResult:
    s = signatures()["T1078"]
    lo, hi = _win(t0, t1)
    # Kết luận đắt giá nhất, và chỉ ra được khi NỐI hai sự kiện lại: thất bại
    # nhiều rồi thành công, từ CÙNG một (IP, máy đích).
    sql = f"""
SELECT source_ip,   -- view v_*_1m DA doi sang chuoi
       host_name                           AS may_dich,
       sum(failures)                       AS so_lan_hong_truoc_do,
       sum(successes)                      AS so_lan_thanh_cong,
       arrayDistinct(arrayFlatten(groupArray(success_users))) AS tai_khoan_bi_chiem,
       minIf(bucket, failures > 0)         AS hong_dau_tien,
       maxIf(bucket, successes > 0)        AS thanh_cong_luc,
       dateDiff('minute', minIf(bucket, failures > 0),
                          maxIf(bucket, successes > 0)) AS phut_tu_hong_den_duoc
FROM soc.v_auth_1m
WHERE bucket BETWEEN '{lo}' AND '{hi}' AND tenant_id = '{tenant}'{_src(sources)}
GROUP BY source_ip, may_dich
HAVING so_lan_hong_truoc_do >= {s['require_preceding_failures']}
   AND so_lan_thanh_cong > 0
   AND phut_tu_hong_den_duoc BETWEEN 0 AND {s['lookback_minutes']}
ORDER BY so_lan_hong_truoc_do DESC
LIMIT 20"""
    return _run("T1078", s, sql, tenant,
                f"Xác thực THÀNH CÔNG từ cùng (IP nguồn, máy đích) ngay sau một "
                f"chuỗi từ {s['require_preceding_failures']} lần thất bại trở "
                f"lên, trong vòng {s['lookback_minutes']} phút. Đây là dấu hiệu "
                f"credential đã bị chiếm — nâng mức nghiêm trọng.",
                **kw)


def _run(tid: str, sig: dict, sql: str, tenant: str, signature: str,
         host: str | None = None, port: int | None = None) -> ProbeResult:
    thresholds = {k: v for k, v in sig.items() if k not in {"name", "tactic"}}
    try:
        r = run_aggregate(sql.strip(), tenant, verified=True,
                          provenance="signal_probe", host=host, port=port)
    except QueryError as e:
        return ProbeResult(tid, sig["name"], sig["tactic"], False, None,
                           thresholds, signature, error=str(e))
    return ProbeResult(tid, sig["name"], sig["tactic"], bool(r.rows), r,
                       thresholds, signature)


PROBES = {"T1046": probe_t1046, "T1110": probe_t1110, "T1078": probe_t1078}


def probe_ml_scores(
    tenant: str,
    t0,
    t1,
    *,
    sources: list[str] | None = None,
    techniques: Sequence[str] = (),
    host: str | None = None,
    port: int | None = None,
) -> list[ProbeResult]:
    """Đọc tín hiệu ML đã vượt ngưỡng & guardrail từ soc.soc_ml_shadow_scores.

    Chỉ được Security Agent gọi khi kỹ thuật tương ứng đang bật chế độ
    `advisory` hoặc `hybrid`. Dùng tài khoản chỉ-đọc `soc_ai_<tenant>`
    (Row Policy bắt buộc) và chỉ trả bảng tổng hợp (AggregateResult verified).
    """
    sigs = signatures()
    lo, hi = _win(t0, t1)
    safe_tenant = tenant.replace("\\", "\\\\").replace("'", "\\'")
    out: list[ProbeResult] = []
    for raw_tid in techniques:
        tid = str(raw_tid).strip().upper()
        if tid not in PROBES:
            continue
        sig = sigs[tid]
        sql = f"""
SELECT entity_key                         AS source_ip,
       source_system                      AS nguon_log,
       model_name                         AS mo_hinh_ml,
       model_version                      AS phien_ban_ml,
       count()                            AS so_cua_so_canh_bao,
       round(max(score), 4)               AS diem_ml_toi_da,
       round(avg(score), 4)               AS diem_ml_trung_binh,
       round(max(threshold), 4)           AS nguong_ml,
       argMax(severity, score)            AS muc_do_ml,
       min(window_start)                  AS bat_dau,
       max(window_end)                    AS ket_thuc
FROM soc.soc_ml_shadow_scores FINAL
WHERE tenant_id = '{safe_tenant}'
  AND technique_id = '{tid}'
  AND would_alert = 1
  AND guardrail_passed = 1
  AND window_end >= '{lo}'
  AND window_start <= '{hi}'{_src(sources)}
GROUP BY entity_key, source_system, model_name, model_version
ORDER BY diem_ml_toi_da DESC, so_cua_so_canh_bao DESC
LIMIT 10"""
        thresholds = {"source": "ml_detector", "guardrail_passed": 1}
        signature = (
            f"Tín hiệu hành vi từ mô hình ML {tid} (notebooks/split) đã vượt ngưỡng "
            "quyết định và vượt qua guardrail chống báo động giả."
        )
        try:
            r = run_aggregate(
                sql.strip(),
                tenant,
                verified=True,
                provenance="ml_probe",
                host=host,
                port=port,
            )
        except QueryError as e:
            out.append(
                ProbeResult(
                    tid,
                    f"{sig['name']} (ML)",
                    sig["tactic"],
                    False,
                    None,
                    thresholds,
                    signature,
                    error=str(e),
                )
            )
            continue
        out.append(
            ProbeResult(
                tid,
                f"{sig['name']} (ML)",
                sig["tactic"],
                bool(r.rows),
                r,
                thresholds,
                signature,
            )
        )
    return out


def run_all(tenant: str, t0, t1, *, sources: list[str] | None = None,
            host=None, port=None) -> list[ProbeResult]:
    """Chạy cả ba phép kiểm tra. Ba truy vấn tổng hợp, rẻ."""
    return [fn(tenant, t0, t1, sources=sources, host=host, port=port)
            for fn in PROBES.values()]

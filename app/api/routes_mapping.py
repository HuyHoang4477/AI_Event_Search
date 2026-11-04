"""Ánh xạ bằng BẢNG HAI CỘT — và YAML chỉ là chế độ nâng cao.

## Vì sao bảng, không phải trình soạn YAML

Khách hàng lần đầu nhìn một file YAML 40 dòng thường bỏ cuộc. Nhưng nhìn một
bảng hai cột thì hiểu ngay:

    trường trong log của bạn          cột chuẩn của hệ thống
    ──────────────────────────        ───────────────────────
    user    (tnguyen, pham, ...)  →   user_name          ▾
    src     (203.0.113.45, ...)   →   source_ip          ▾
    result  (fail, ok)            →   event_outcome      ▾  [+ bảng đổi giá trị]

Hệ thống điền sẵn phần đoán được, người dùng sửa phần còn lại. YAML **sinh ra
từ bảng**, mở xem và sửa tay được khi cần — nên người thạo không bị chặn, còn
người mới không bị doạ.

Kéo-thả cố ý KHÔNG làm: với 57 cột đích thì kéo-thả bắt cuộn nhiều và không gõ
tìm được. Một hộp chọn có tìm kiếm nhanh hơn hẳn, và dùng được trên màn hình
nhỏ.

## Ba mức hỗ trợ, tăng dần

    1. Đoán bằng luật    `detect.guess_column()` — tức thì, không tốn gì,
                         khớp được khoảng 60% trường có tên thông dụng
    2. AI gợi ý          gửi tên trường + 3 giá trị mẫu, AI đề xuất cột đích
                         cho những trường luật không đoán được
    3. Người quyết       mọi đề xuất đều phải bấm duyệt mới có hiệu lực

Mức 3 là bất biến: **AI tham gia vào giai đoạn THIẾT KẾ quy tắc, không tham
gia vào giai đoạn THỰC THI** (mục 3B.4). Lúc nạp hàng triệu dòng thì chỉ có
YAML chạy, không có lời gọi AI nào.
"""

from __future__ import annotations

import hashlib
import logging
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from app.api.deps import CurrentUser, current_user
from app.db.engine import fetch_all, fetch_one
from app.query.catalog import get_catalog

router = APIRouter(prefix="/api/mapping", tags=["mapping"])
log = logging.getLogger("aes.mapping")

# Cột hệ thống TỰ điền, khách hàng không ánh xạ vào được.
TU_DIEN = {"tenant_id", "ingested_at", "parser_version",
           "mapping_rule_version", "collector_id"}

NHOM = [
    ("Thời gian & định danh", ["timestamp", "event_end", "event_id",
                               "source_system", "event_kind", "event_category",
                               "event_action", "event_outcome", "event_code"]),
    ("Nguồn quan sát", ["observer_vendor", "observer_product", "observer_type",
                        "observer_host", "agent_id"]),
    ("Mạng", ["source_ip", "destination_ip", "source_port", "destination_port",
              "network_transport", "network_protocol", "network_direction",
              "network_connection_state", "network_duration"]),
    ("Lưu lượng", ["source_bytes", "destination_bytes", "source_packets",
                   "destination_packets"]),
    ("Danh tính & xác thực", ["host_name", "user_name", "user_domain",
                              "logon_type", "auth_failure_reason",
                              "auth_package"]),
    ("Tiến trình & tệp", ["process_name", "process_command_line", "process_pid",
                          "process_parent_name", "process_parent_pid",
                          "file_path", "file_hash_sha256"]),
    ("Web", ["http_method", "http_response_status_code", "url_path",
             "url_domain", "url_query", "user_agent"]),
    ("Phát hiện & làm giàu", ["rule_name", "rule_severity",
                              "enrich_geo_country_iso"]),
    ("Khác", ["message"]),
]


@router.get("/columns")
def columns(user: CurrentUser = Depends(current_user)) -> dict:
    """Danh sách cột đích cho hộp chọn, gom theo nhóm.

    Gom nhóm chứ không liệt kê phẳng 50 cột: người dùng tìm theo *loại thông
    tin* ("đây là trường về mạng"), không tìm theo bảng chữ cái.
    """
    cat = get_catalog()
    tra = {c.name: c for c in cat.columns_of("soc_unified_events")}

    nhom = []
    da_dung = set()
    for ten, cols in NHOM:
        muc = []
        for name in cols:
            c = tra.get(name)
            if c is None or name in TU_DIEN:
                continue
            da_dung.add(name)
            muc.append({
                "name": name, "role": c.role, "type": c.ch_type,
                "description": c.description,
                "examples": list(c.examples or [])[:3],
                "enum_values": list(c.enum_values or [])[:8],
            })
        if muc:
            nhom.append({"group": ten, "columns": muc})

    con_lai = [c for n, c in tra.items()
               if n not in da_dung and n not in TU_DIEN]
    if con_lai:
        nhom.append({"group": "Chưa phân nhóm", "columns": [
            {"name": c.name, "role": c.role, "type": c.ch_type,
             "description": c.description, "examples": list(c.examples or [])[:3],
             "enum_values": []} for c in con_lai]})

    return {"groups": nhom,
            "auto_filled": sorted(TU_DIEN),
            "note": "Những cột ở 'auto_filled' do hệ thống tự điền, không "
                    "cần ánh xạ."}


# ══════════════════════════════════════════════════════════════════════
# Bảng -> YAML
# ══════════════════════════════════════════════════════════════════════

class FieldMap(BaseModel):
    """Một dòng trong bảng ánh xạ."""

    model_config = ConfigDict(extra="forbid")

    source_field: str = Field(min_length=1, max_length=120)
    target_column: str = Field(min_length=1, max_length=64)
    transform: list[Literal["lower", "upper", "trim", "strip_domain",
                            "basename"]] = Field(default_factory=list)
    parse: str | None = None                  # định dạng thời gian
    cast: str | None = None                   # ép kiểu
    lookup: dict[str, str] = Field(default_factory=dict)
    default: str | None = None


class ConstMap(BaseModel):
    model_config = ConfigDict(extra="forbid")

    target_column: str = Field(min_length=1, max_length=64)
    value: str = Field(max_length=200)


class BuildRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_key: str = Field(min_length=3, max_length=40)
    display_name: str = Field(default="", max_length=200)
    format: Literal["text", "jsonl", "csv", "tsv"] = "text"
    pattern_name: str = "mau_1"
    regex: str = ""
    fields: list[FieldMap] = Field(default_factory=list, max_length=80)
    constants: list[ConstMap] = Field(default_factory=list, max_length=20)
    observer_vendor: str = ""
    observer_product: str = ""
    observer_type: str = "endpoint"
    min_parse_rate: float = Field(default=0.95, ge=0.0, le=1.0)


# Thu tu uu tien khi chon truong de bam ma su kien: cang PHAN BIET duoc
# nhieu dong cang tot. `timestamp` luon dung dau vi no co mat trong moi nguon.
_UU_TIEN_MA = ["timestamp", "host_name", "user_name", "source_ip",
               "source_port", "event_action", "event_code", "process_pid",
               "url_path", "destination_ip", "destination_port"]


def _truong_ma(da_anh_xa: list[str]) -> list[str]:
    """Chon truong de bam `event_id`, CHI tu nhung cot that su duoc anh xa.

    DA VAP: cho nay tung ghi cung `[timestamp, host_name, user_name,
    source_ip, event_action]`. Mot quy tac chi anh xa timestamp + user_name
    se sinh ra YAML tham chieu ba cot khong ton tai, va bo doc tu choi ngay.
    Bo tu kiem o cuoi ham bat duoc — nhung neu khong co bo tu kiem do thi loi
    se no o buoc nap, xa cho gay ra no.

    Luon giu `timestamp`, va them toi da bon cot phan biet nhat. Chi mot
    truong thi nhieu dong log giong nhau se cung ma va bi khu trung nham.
    """
    co = set(da_anh_xa)
    chon = [c for c in _UU_TIEN_MA if c in co][:5]
    if "timestamp" not in chon:
        chon.insert(0, "timestamp")
    # Van con qua it -> lay them bat cu cot nao da anh xa.
    if len(chon) < 2:
        chon += [c for c in sorted(co) if c not in chon][:2]
    return chon


def _q(v: str) -> str:
    """Bọc giá trị cho YAML an toàn — luôn dùng nháy kép và thoát đúng."""
    import json
    return json.dumps(str(v), ensure_ascii=False)


@router.post("/build-yaml")
def build_yaml(req: BuildRequest,
               user: CurrentUser = Depends(current_user)) -> dict:
    """Dựng YAML từ bảng ánh xạ.

    Làm ở MÁY CHỦ chứ không ở giao diện: sinh YAML là chỗ dễ sai lặng lẽ
    (thoát chuỗi, thứ tự khoá, kiểu dữ liệu), và nếu giao diện tự sinh thì
    một bản web cũ sẽ tạo ra YAML mà máy chủ mới không hiểu. Một chỗ sinh,
    một chỗ đọc.
    """
    cat = get_catalog()
    hop_le = {c.name for c in cat.columns_of("soc_unified_events")}

    dich = [f.target_column for f in req.fields] + \
           [c.target_column for c in req.constants]
    la = sorted({d for d in dich if d not in hop_le})
    if la:
        raise HTTPException(400, f"không có cột đích: {', '.join(la)}")
    tu_dien = sorted(set(dich) & TU_DIEN)
    if tu_dien:
        raise HTTPException(
            400, f"cột {', '.join(tu_dien)} do hệ thống tự điền, "
                 f"không ánh xạ vào được")
    trung = sorted({d for d in dich if dich.count(d) > 1})
    if trung:
        raise HTTPException(
            400, f"cột đích bị ánh xạ nhiều lần: {', '.join(trung)}")
    if "timestamp" not in dich:
        raise HTTPException(
            400, "bắt buộc phải ánh xạ cột 'timestamp' — nó là khoá phân "
                 "vùng và khoá sắp xếp, thiếu nó thì không nạp được")

    d = ["# Sinh tự động từ bảng ánh xạ. Sửa tay thoải mái — file này là",
         "# nguồn sự thật, giao diện chỉ là một cách soạn nó.",
         "",
         f"id: {req.source_key}",
         "version: 1",
         f"display_name: {_q(req.display_name or req.source_key)}",
         "observer:",
         f"  vendor: {_q(req.observer_vendor or 'không rõ')}",
         f"  product: {_q(req.observer_product or req.source_key)}",
         f"  type: {_q(req.observer_type)}",
         "",
         "parse:",
         f"  format: {req.format}"]

    if req.format == "text":
        if not req.regex.strip():
            raise HTTPException(
                400, "định dạng 'text' cần một mẫu regex để bóc trường")
        d += ["  patterns:",
              f"    - name: {req.pattern_name}",
              f"      regex: {_q(req.regex.strip())}"]
    d += ["  on_no_match: keep_unparsed", "", "map:"]

    for f in req.fields:
        phan = [f"from: {f.source_field}"]
        if f.lookup:
            phan.append("lookup: {" + ", ".join(
                f"{_q(k)}: {_q(v)}" for k, v in f.lookup.items()) + "}")
        if f.default is not None:
            phan.append(f"default: {_q(f.default)}")
        if f.transform:
            phan.append("transform: [" + ", ".join(f.transform) + "]")
        if f.parse:
            phan.append(f"parse: {f.parse}")
        if f.cast and f.cast != "str":
            phan.append(f"type: {f.cast}")
        d.append(f"  {f.target_column}: {{{', '.join(phan)}}}")

    for c in req.constants:
        d.append(f"  {c.target_column}: {{const: {_q(c.value)}}}")

    d += ["",
          '# Trường không ánh xạ sẽ tự rơi vào extra_fields — KHÔNG mất gì.',
          f'extra_fields: {{mode: rest, prefix: "{req.source_key}."}}',
          "",
          "# Mã sự kiện băm từ NỘI DUNG, nên nạp lại cùng một file ra cùng",
          "# một mã và không bị trùng.",
          "event_id:",
          "  strategy: hash",
          f"  fields: [{', '.join(_truong_ma(dich))}]",
          "",
          "quality:",
          f"  - {{check: parse_rate, threshold: {req.min_parse_rate}, severity: error}}",
          "  - {check: not_null, column: timestamp, threshold: 1.0, severity: error}"]

    yaml_text = "\n".join(d) + "\n"

    # Kiểm ngay bằng chính bộ đọc thật — sinh ra YAML mà không đọc lại được
    # thì lỗi sẽ nổ ở bước sau, xa chỗ gây ra nó.
    from app.data.mapping import spec
    import yaml as _yaml
    try:
        spec.MappingRule.model_validate(_yaml.safe_load(yaml_text))
    except Exception as e:  # noqa: BLE001
        raise HTTPException(
            500, f"YAML sinh ra không hợp lệ (lỗi của hệ thống, không phải "
                 f"của bạn): {str(e)[:400]}") from None

    return {"yaml": yaml_text,
            "mapped_columns": sorted(dich),
            "unmapped_note": "Trường nguồn không có trong bảng sẽ vào "
                             "extra_fields, truy vấn được nhưng chậm hơn."}


# ══════════════════════════════════════════════════════════════════════
# AI gợi ý ánh xạ
# ══════════════════════════════════════════════════════════════════════

class ProposeField(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    samples: list[str] = Field(default_factory=list, max_length=5)


class ProposeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    fields: list[ProposeField] = Field(min_length=1, max_length=60)
    # Gửi kèm giá trị mẫu hay không. Mặc định CÓ vì nó cải thiện rõ rệt —
    # `user=tnguyen` rõ nghĩa hơn hẳn chỉ mỗi tên `user`.
    include_samples: bool = True


class DeXuat(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_field: str
    target_column: str
    confidence: Literal["cao", "vua", "thap"]
    reason: str = Field(max_length=200)


class KetQuaDeXuat(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mappings: list[DeXuat] = Field(default_factory=list, max_length=60)
    notes: str = Field(default="", max_length=600)


@router.post("/propose")
def propose(req: ProposeRequest,
            user: CurrentUser = Depends(current_user)) -> dict:
    """AI đề xuất cột đích cho từng trường nguồn.

    Đây là chỗ DUY NHẤT trong toàn bộ đường nạp dữ liệu có AI tham gia, và nó
    chỉ ĐỀ XUẤT — người dùng phải bấm duyệt mới có hiệu lực (mục 3B.4).

    Lúc nạp thật hàng triệu dòng thì không có lời gọi AI nào: chỉ có YAML chạy.
    Ba lý do: kết quả phải lặp lại được, không ai trả nổi tiền gọi AI cho từng
    dòng log, và log thô không được rời khỏi hệ thống.

    ⚠️ Nếu `include_samples` bật và đang dùng LLM đám mây thì vài giá trị mẫu
    CÓ đi ra ngoài. Giao diện nói rõ điều đó ngay cạnh nút.
    """
    request_hash = hashlib.sha256(
        repr([(f.name, f.samples if req.include_samples else [])
              for f in req.fields]).encode("utf-8")
    ).hexdigest()[:12]
    log.info("mapping.propose.start tenant=%s fields=%d include_samples=%s "
             "request_hash=%s", user.tenant_id, len(req.fields),
             req.include_samples, request_hash)

    cat = get_catalog()
    cot = [c for c in cat.columns_of("soc_unified_events")
           if c.name not in TU_DIEN]

    # Đoán bằng luật trước. Rẻ, tức thì, và nó đã phủ phần lớn tên thông dụng —
    # AI chỉ cần lo phần khó.
    from app.data.mapping.detect import guess_column
    luat = {f.name: guess_column(f.name) for f in req.fields}
    can_ai = [f for f in req.fields if not luat.get(f.name)]

    ket_qua = [{"source_field": f.name, "target_column": luat[f.name],
                "confidence": "cao", "reason": "khớp tên thông dụng",
                "source": "luật"}
               for f in req.fields if luat.get(f.name)]
    log.info("mapping.propose.rule_pass tenant=%s rule_mapped=%d ai_candidates=%d "
             "rule_fields=%s ai_fields=%s", user.tenant_id, len(ket_qua),
             len(can_ai), [f.name for f in req.fields if luat.get(f.name)],
             [f.name for f in can_ai])

    if not can_ai:
        log.info("mapping.propose.done tenant=%s used_ai=False mappings=%d",
                 user.tenant_id, len(ket_qua))
        return {"mappings": ket_qua, "used_ai": False,
                "notes": "Mọi trường đều khớp bằng luật, không cần gọi AI."}

    danh_muc = "\n".join(
        f"- {c.name} ({c.role}): {c.description}"
        + (f" Ví dụ: {', '.join(str(x) for x in list(c.examples)[:3])}"
           if c.examples else "")
        for c in cot)
    mo_ta = "\n".join(
        f"- {f.name}" + (f"  ví dụ: {', '.join(f.samples[:3])}"
                         if req.include_samples and f.samples else "")
        for f in can_ai)
    from app.llm.base import LLMError, system, user as user_msg
    from app.llm.registry import build_provider

    sys_text = (
        "Bạn giúp ánh xạ trường log của khách hàng vào bộ cột chuẩn của một "
        "hệ thống giám sát an ninh.\n\n"
        "## BỘ CỘT CHUẨN\n" + danh_muc + "\n\n"
        "## LUẬT\n"
        "1. Chỉ được dùng tên cột CÓ trong danh sách trên. Không bịa tên mới.\n"
        "2. Không chắc thì BỎ QUA trường đó, đừng đoán bừa. Trường bị bỏ qua "
        "sẽ tự rơi vào extra_fields và không mất gì — còn ánh xạ sai thì làm "
        "hỏng mọi truy vấn sau này.\n"
        "3. Mỗi cột đích chỉ dùng cho MỘT trường nguồn.\n"
        "4. `reason` viết tiếng Việt, ngắn gọn, nói vì sao khớp.\n"
        "5. `confidence`: cao khi tên VÀ giá trị mẫu đều khớp; thấp khi chỉ "
        "đoán theo tên viết tắt.")
    log.info("mapping.propose.prompt tenant=%s catalog_columns=%d "
             "candidate_fields=%d prompt_chars=%d sample_values_sent=%s",
             user.tenant_id, len(cot), len(can_ai), len(sys_text) + len(mo_ta),
             req.include_samples)

    try:
        log.info("mapping.propose.llm.start tenant=%s provider_configured=True",
                 user.tenant_id)
        res = build_provider().structured(
            [system(sys_text),
             user_msg("Các trường cần ánh xạ:\n" + mo_ta)],
            KetQuaDeXuat)
        parsed: KetQuaDeXuat = res.parsed
        log.info("mapping.propose.llm.result tenant=%s provider=%s model=%s "
                 "attempts=%d latency_ms=%d returned_mappings=%d repair_count=%d",
                 user.tenant_id, res.provider, res.model, res.attempts,
                 res.latency_ms, len(parsed.mappings), len(res.repair_log))
    except LLMError as e:
        # AI hỏng không được làm hỏng cả màn hình: phần đoán bằng luật vẫn
        # dùng được, người dùng ánh xạ tay phần còn lại.
        log.warning("mapping.propose.llm.failed tenant=%s error_type=%s "
                    "error=%s", user.tenant_id, type(e).__name__, str(e)[:200])
        return {"mappings": ket_qua, "used_ai": False,
                "error": str(e)[:200],
                "notes": "Không gọi được AI. Phần đoán bằng luật vẫn dùng "
                         "được; những trường còn lại hãy chọn tay."}

    hop_le = {c.name for c in cot}
    da_dung = {m["target_column"] for m in ket_qua}
    for m in parsed.mappings:
        if m.target_column not in hop_le or m.target_column in da_dung:
            continue          # AI bịa tên cột hoặc trùng cột -> bỏ qua
        da_dung.add(m.target_column)
        ket_qua.append({"source_field": m.source_field,
                        "target_column": m.target_column,
                        "confidence": m.confidence, "reason": m.reason,
                        "source": "AI"})

    accepted = len(ket_qua)
    log.info("mapping.propose.done tenant=%s used_ai=True mappings=%d "
             "accepted_ai_mappings=%d rejected_or_duplicate=%d",
             user.tenant_id, accepted, accepted - len([x for x in ket_qua
             if x.get("source") == "luật"]), len(parsed.mappings) -
             (accepted - len([x for x in ket_qua if x.get("source") == "luật"])))
    return {"mappings": ket_qua, "used_ai": True,
            "sent_samples": req.include_samples,
            "notes": parsed.notes}


# ══════════════════════════════════════════════════════════════════════
# Thư viện mẫu — quy tắc lưu lâu dài, dùng cho nhiều nguồn
# ══════════════════════════════════════════════════════════════════════

class SaveTemplate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    template_key: str = Field(min_length=3, max_length=40,
                              pattern=r"^[a-z][a-z0-9_]*$")
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=500)
    yaml: str = Field(min_length=10, max_length=100_000)


@router.get("/templates")
def list_templates(user: CurrentUser = Depends(current_user)) -> dict:
    """Mẫu dựng sẵn của hệ thống + mẫu do chính khách hàng lưu.

    Đây là câu trả lời cho "quy tắc có dùng cho nhiều nguồn được không": viết
    một lần cho `auth.log`, dùng cho cả 50 máy Linux — vì định dạng giống
    nhau, chỉ khác nội dung.
    """
    rows = fetch_all(
        "SELECT id, template_key, name, description, builtin, use_count, "
        "       length(yaml_content) AS co_lon "
        "FROM mapping_templates "
        "WHERE tenant_id IS NULL OR tenant_id = %s "
        "ORDER BY builtin DESC, use_count DESC, name",
        (user.tenant_id,))
    return {"items": [
        {"id": r["id"], "key": r["template_key"], "name": r["name"],
         "description": r["description"], "builtin": r["builtin"],
         "use_count": r["use_count"], "size": r["co_lon"]} for r in rows]}


@router.get("/templates/{template_id}")
def get_template(template_id: int,
                 user: CurrentUser = Depends(current_user)) -> dict:
    r = fetch_one(
        "SELECT id, template_key, name, description, yaml_content, builtin "
        "FROM mapping_templates WHERE id = %s "
        "AND (tenant_id IS NULL OR tenant_id = %s)",
        (template_id, user.tenant_id))
    if r is None:
        raise HTTPException(404, "không có mẫu này")
    return {"id": r["id"], "key": r["template_key"], "name": r["name"],
            "description": r["description"], "yaml": r["yaml_content"],
            "builtin": r["builtin"]}


@router.post("/templates")
def save_template(req: SaveTemplate,
                  user: CurrentUser = Depends(current_user)) -> dict:
    """Lưu quy tắc đang soạn thành mẫu dùng lại.

    Kiểm YAML trước khi lưu: một mẫu hỏng nằm trong thư viện còn tệ hơn không
    có mẫu nào, vì người sau sẽ tin nó.
    """
    from app.data.mapping import spec
    import yaml as _yaml
    try:
        spec.MappingRule.model_validate(_yaml.safe_load(req.yaml))
    except Exception as e:  # noqa: BLE001
        raise HTTPException(
            400, f"Quy tắc không hợp lệ, chưa lưu được:\n{str(e)[:500]}") from None

    from app.db.engine import connection
    with connection() as conn:
        row = conn.execute(
            """
            INSERT INTO mapping_templates
                (tenant_id, template_key, name, description, yaml_content,
                 builtin, created_by)
            VALUES (%s, %s, %s, %s, %s, false, %s)
            ON CONFLICT (tenant_id, template_key) WHERE tenant_id IS NOT NULL
            DO UPDATE SET name = EXCLUDED.name,
                          description = EXCLUDED.description,
                          yaml_content = EXCLUDED.yaml_content,
                          updated_at = now()
            RETURNING id
            """,
            (user.tenant_id, req.template_key, req.name, req.description,
             req.yaml, user.user_id)).fetchone()
    return {"ok": True, "id": row["id"], "key": req.template_key}


@router.delete("/templates/{template_id}")
def delete_template(template_id: int,
                    user: CurrentUser = Depends(current_user)) -> dict:
    from app.db.engine import connection
    with connection() as conn:
        # Chỉ xoá được mẫu CỦA MÌNH. Mẫu dựng sẵn (tenant_id NULL) không xoá
        # được, nên điều kiện phải so bằng chứ không phải `IS NULL OR`.
        n = conn.execute(
            "DELETE FROM mapping_templates "
            "WHERE id = %s AND tenant_id = %s AND builtin = false",
            (template_id, user.tenant_id)).rowcount
    if not n:
        raise HTTPException(
            404, "không có mẫu này, hoặc đây là mẫu dựng sẵn không xoá được")
    return {"ok": True}

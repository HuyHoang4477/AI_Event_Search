"""Khách hàng tự nạp dữ liệu của mình — ba bước, năm điểm cuối.

## Luồng, cố ý giữ đơn giản

    1. PHÂN TÍCH   gửi file mẫu  -> hệ thống tự dò định dạng, tự soạn quy tắc
                                    ánh xạ nháp, và cho xem trước
    2. CHẠY THỬ    sửa quy tắc   -> xem TRƯỚC/SAU và kết quả kiểm chất lượng
    3. NẠP THẬT    bấm duyệt     -> dữ liệu vào ClickHouse

Bước 1 làm hộ phần khó nhất (đoán tên cột), bước 2 để người sửa, bước 3 mới
ghi. Không có bước nào bắt người dùng viết YAML từ số không.

## Hai đường vào dữ liệu

**Tải file lên** — hợp với log xuất ra file, điều tra một lần.

**Nối tới CSDL có sẵn** — hệ thống KÉO dữ liệu về rồi mới ánh xạ, chứ không
truy vấn trực tiếp sang CSDL của khách mỗi lần hỏi. Ba lý do:

  - Toàn bộ luận điểm an toàn dựa vào **danh mục cột** và bốn lớp kiểm duyệt.
    Truy vấn thẳng sang một CSDL lạ thì không có danh mục, không cưỡng chế
    được luật "chỉ trả về số liệu tổng hợp".
  - ClickHouse có hàm bảng `postgresql()`, `mysql()`, `url()` để đọc CSDL
    ngoài ngay trong câu SELECT — nhưng **chính những hàm đó đã bị bộ kiểm
    duyệt lớp 2 cấm**, vì chúng là đường gọi ra mạng ngoài từ bên trong một
    câu truy vấn. Mở lại cho tiện là tự phá rào của mình.
  - Kéo về rồi ánh xạ thì dữ liệu của khách đi qua đúng cùng một đường với
    mọi nguồn khác: cùng bộ cột chung, cùng phép kiểm chất lượng, cùng bảng
    đếm sẵn.

## Ranh giới

Mọi điểm cuối ở đây là **của con người**, không có công cụ nào của tác tử
chạm tới. Tác tử không tải được file, không nối được CSDL, không sửa được
quy tắc ánh xạ. Đó là mục 3B.4 của kế hoạch: AI tham gia vào giai đoạn THIẾT
KẾ quy tắc, không tham gia vào giai đoạn THỰC THI.
"""

from __future__ import annotations

from app.data.mapping.engine import split_lines
import re
import hashlib
import pathlib
import logging

from fastapi import (APIRouter, Depends, File, Form, HTTPException, UploadFile)
from pydantic import BaseModel, ConfigDict, Field

from app.api.deps import CurrentUser, current_user, lead_user
from app.data import pipeline
from app.data.mapping import detect, spec

router = APIRouter(prefix="/api/ingest", tags=["ingest"])
log = logging.getLogger("aes.ingest")

MAX_BYTES = 20 * 1024 * 1024          # 20 MB — đủ cho file mẫu
MAX_PREVIEW_LINES = 500
MAX_SAMPLE_CHARS = 20_000
SOURCE_KEY = re.compile(r"^[a-z][a-z0-9_]{2,40}$")


def _doc_sample(text: str) -> str:
    """Chỉ giữ vài trăm dòng đầu để phân tích. Không cần hơn."""
    import json

    source = text.lstrip("\ufeff")
    decoder = json.JSONDecoder()
    pos = 0
    records: list[str] = []
    try:
        while pos < len(source) and len(records) < MAX_PREVIEW_LINES:
            while pos < len(source) and source[pos].isspace():
                pos += 1
            if pos >= len(source):
                break
            start = pos
            value, pos = decoder.raw_decode(source, pos)
            # ĐÃ VẤP: vỏ bọc `{"Records": [...]}` (CloudTrail từ S3) hay
            # `{"events": [...]}` từng bị giữ nguyên thành MỘT bản ghi khổng lồ,
            # vượt giới hạn -> bị bỏ -> rơi xuống nhánh cắt 500 dòng đầu ->
            # JSON gãy giữa chừng. Bóc vỏ, rồi thêm TỪNG bản ghi tới giới hạn.
            from app.data.mapping.engine import unwrap_records
            items = unwrap_records(value)
            if len(items) == 1 and items[0] is value and isinstance(value, dict):
                values = [source[start:pos]]
            else:
                values = [json.dumps(item, ensure_ascii=False, separators=(",", ":"))
                          for item in items if isinstance(item, dict)]
            size = sum(len(x) + 1 for x in records)
            full = False
            for v in values:
                if size + len(v) + 1 > MAX_SAMPLE_CHARS and records:
                    full = True
                    break
                records.append(v)
                size += len(v) + 1
            if full:
                break
        if records:
            return "\n".join(records)
    except json.JSONDecodeError:
        pass
    return "\n".join(split_lines(text)[:MAX_PREVIEW_LINES])


def _load_rule(yaml_text: str) -> spec.MappingRule:
    import yaml as _yaml
    try:
        data = _yaml.safe_load(yaml_text)
    except Exception as e:  # noqa: BLE001
        raise HTTPException(400, f"YAML không đọc được: {str(e)[:300]}") from None
    if not isinstance(data, dict):
        raise HTTPException(400, "YAML phải là một object ở cấp cao nhất")
    try:
        rule = spec.MappingRule.model_validate(data)
        log.debug("mapping.rule.valid source=%s format=%s patterns=%d maps=%d "
                  "rule_hash=%s", rule.id, rule.parse.format,
                  len(rule.parse.patterns), len(rule.map),
                  hashlib.sha256(yaml_text.encode("utf-8")).hexdigest()[:12])
        return rule
    except Exception as e:  # noqa: BLE001
        raise HTTPException(
            400, f"Quy tắc ánh xạ không hợp lệ:\n{str(e)[:900]}") from None


def _check_key(rule: spec.MappingRule) -> None:
    """`id` của quy tắc thành giá trị cột `source_system`, nên phải sạch.

    Không kiểm thì một `id` có dấu nháy hoặc khoảng trắng sẽ lọt vào chuỗi
    phân vùng ClickHouse — nơi nó được ghép thành câu lệnh.
    """
    if not SOURCE_KEY.match(rule.id or ""):
        raise HTTPException(
            400, f"`id` = '{rule.id}' không hợp lệ. Chỉ dùng chữ thường, số "
                 f"và gạch dưới, bắt đầu bằng chữ, dài 3–41 ký tự.")


def _read_upload(file: UploadFile):
    """Đọc file tải lên: giải nén (.gz/.zip) và tự nhận encoding."""
    from app.data.upload import UploadError, read_upload

    raw = file.file.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise HTTPException(413, f"File quá {MAX_BYTES // 1024 // 1024} MB.")
    if not raw:
        raise HTTPException(400, "File rỗng.")
    log.debug("upload.read filename=%s content_type=%s bytes=%d sha256=%s",
              file.filename or "(không tên)", file.content_type or "",
              len(raw), hashlib.sha256(raw).hexdigest()[:16])
    try:
        d = read_upload(raw)
    except UploadError as e:
        raise HTTPException(400, str(e)) from None
    log.info("upload.decoded filename=%s encoding=%s compression=%s chars=%d",
             file.filename or "(không tên)", d.encoding, d.compression or "-",
             len(d.text))
    return d


def _text_from_upload(file: UploadFile) -> str:
    return _read_upload(file).text


# ══════════════════════════════════════════════════════════════════════
# BƯỚC 1 — phân tích file mẫu, soạn quy tắc nháp
# ══════════════════════════════════════════════════════════════════════

def _match_templates(sample: str) -> list[dict]:
    """Gợi ý mẫu dựng sẵn — lỗi ở đây KHÔNG được làm hỏng bước phân tích."""
    try:
        from app.data.mapping import templates
        return templates.match(sample)
    except Exception as e:  # noqa: BLE001
        log.warning("mapping.template_match.failed error=%s", e)
        return []


@router.post("/analyze")
async def analyze(file: UploadFile = File(...),
                  source_key: str = Form("nguon_moi"),
                  user: CurrentUser = Depends(lead_user)) -> dict:
    """Dò định dạng, đoán tên cột, soạn sẵn một quy tắc ánh xạ nháp."""
    decoded = _read_upload(file)
    text = decoded.text
    sample = _doc_sample(text)
    log.info("mapping.analyze.start tenant=%s filename=%s total_lines=%d "
             "sample_lines=%d sample_bytes=%d", user.tenant_id,
             file.filename or "(không tên)", len(split_lines(text)),
             len(split_lines(sample)), len(sample.encode("utf-8")))
    det = detect.detect(sample)
    log.info("mapping.analyze.result tenant=%s filename=%s format=%s pattern=%s "
             "match_rate=%.4f fields=%d mapped=%d unmapped=%d fields_names=%s",
             user.tenant_id, file.filename or "(không tên)", det.format,
             det.pattern_name or "(none)", det.match_rate, len(det.fields),
             len(det.mapped), len(det.unmapped),
             [f.name for f in det.fields])

    sample = _doc_sample(text)
    return {
        "file_name": file.filename,
        "encoding": decoded.encoding,
        "compression": decoded.compression,
        "inner_name": decoded.inner_name,
        "notes": decoded.notes or [],
        # Kết quả dò: DÙNG CHUNG với /api/mapping/infer-pattern (detect.py).
        **detect.detection_payload(det),
        # Quy tắc NHÁP — người dùng sửa rồi mới nạp. Đây là chỗ tiết kiệm công
        # nhất: không ai phải viết YAML từ số không.
        "draft_yaml": detect.draft_yaml(det, source_key),
        "sample_text": sample,
        # Mẫu dựng sẵn khớp với file này (FortiGate, Cisco ASA, Sysmon...).
        # Chạy trên đoạn mẫu đã giới hạn, không chạy trên cả file 20 MB.
        "template_matches": _match_templates(sample),
    }


# ══════════════════════════════════════════════════════════════════════
# BƯỚC 2 — chạy thử
# ══════════════════════════════════════════════════════════════════════

class DryRunRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    yaml: str = Field(min_length=10, max_length=100_000)
    sample_text: str = Field(min_length=1, max_length=2_000_000)
    year_hint: int | None = None


@router.post("/dry-run")
def dry_run(req: DryRunRequest,
            user: CurrentUser = Depends(lead_user)) -> dict:
    """Áp quy tắc lên file mẫu, KHÔNG ghi gì.

    Chạy đúng đường của lần nạp thật (`pipeline.ingest` với `dry_run=True`),
    nên thứ nhìn thấy ở đây chính là thứ sẽ được tạo ra — kể cả kết quả kiểm
    chất lượng. Xem trước mà đi đường khác thì nó không còn là xem trước.
    """
    rule = _load_rule(req.yaml)
    _check_key(rule)
    lines = split_lines(req.sample_text)
    log.info("mapping.dry_run.start tenant=%s source=%s format=%s lines=%d "
             "year_hint=%s", user.tenant_id, rule.id, rule.parse.format,
             len(lines), req.year_hint)

    r = pipeline.ingest(rule=rule, data=lines, tenant=user.tenant_id,
                        dry_run=True, year_hint=req.year_hint,
                        input_label="(chạy thử)", preview_rows=8,
                        log_registry=False)
    log.info("mapping.dry_run.result tenant=%s source=%s ok=%s rows_in=%d "
             "rows_out=%d unparsed=%d parse_rate=%.4f pattern_hits=%s "
             "blocking=%s quality=%s", user.tenant_id, rule.id, r.ok,
             r.rows_in, r.rows_out, r.rows_unparsed, r.parse_rate,
             r.pattern_hits, r.blocking,
             [(q["check"], q["passed"], q["observed"]) for q in r.quality])
    return {
        "ok": r.ok, "rows_in": r.rows_in, "rows_out": r.rows_out,
        "rows_unparsed": r.rows_unparsed,
        "parse_rate": round(r.parse_rate, 4),
        "pattern_hits": r.pattern_hits,
        "cast_failures": r.cast_failures,
        # B14: lệch so với mức bình thường của nguồn này (nếu đã có lịch sử)
        "drift": r.drift,
        "unparsed_samples": r.unparsed_samples,
        "quality": r.quality, "blocking": r.blocking,
        "preview": r.preview, "error": r.error,
    }


# ══════════════════════════════════════════════════════════════════════
# BƯỚC 3 — nạp thật
# ══════════════════════════════════════════════════════════════════════

# ══════════════════════════════════════════════════════════════════════
# FILE MẪU — để người mới có thứ để thử ngay
# ══════════════════════════════════════════════════════════════════════
# Danh sách CỐ ĐỊNH (khoá -> file): không nhận đường dẫn từ người dùng nên không
# thể đọc file ngoài danh sách (path traversal).
_RAW = pathlib.Path(__file__).resolve().parents[2] / "datasets" / "raw"
SAMPLES: dict[str, dict] = {
    "auth_csv": {"path": "_samples/sample_auth_events.csv", "title": "Đăng nhập (CSV)",
                 "source_key": "dang_nhap_csv", "format": "CSV",
                 "desc": "40 sự kiện đăng nhập, có chuỗi dò mật khẩu từ 203.0.113.45."},
    "sshd": {"path": "linux-auth/sample_auth.log", "title": "SSH Linux (auth.log)",
             "source_key": "sshd_demo", "format": "syslog",
             "desc": "133 dòng syslog, có chuỗi dò mật khẩu rồi đăng nhập thành công."},
    "apache": {"path": "apache/sample_access.log", "title": "Apache access log",
               "source_key": "apache_demo", "format": "Apache combined",
               "desc": "437 request web, có đợt quét đường dẫn."},
    "cef": {"path": "_samples/sample_cef.log", "title": "Tường lửa (CEF)",
            "source_key": "firewall_cef", "format": "CEF",
            "desc": "12 sự kiện CEF: quét cổng và chặn kết nối."},
    "leef": {"path": "_samples/sample_leef.log", "title": "IDS (LEEF)",
             "source_key": "ids_leef", "format": "LEEF 1.0",
             "desc": "8 sự kiện LEEF, thời gian dạng epoch ms."},
    "winxml": {"path": "_samples/sample_windows_events.xml",
               "title": "Windows Event XML", "source_key": "windows_xml",
               "format": "XML",
               "desc": "6 sự kiện 4625/4624 xuất từ Event Viewer."},
    "suricata": {"path": "_customer_upload/suricata.json", "title": "Suricata IDS (JSON)",
                 "source_key": "suricata_ids", "format": "JSONL",
                 "desc": "3 cảnh báo IDS, JSON lồng nhau."},
    "zeek": {"path": "zeek/conn.log", "title": "Zeek conn.log",
             "source_key": "zeek_conn", "format": "TSV (Zeek)",
             "desc": "Log kết nối mạng, tên cột lấy từ dòng #fields."},
}


@router.get("/samples")
def list_samples(user: CurrentUser = Depends(current_user)) -> dict:
    return {"items": [
        {"key": k, **{f: v[f] for f in ("title", "source_key", "format", "desc")},
         "size": (_RAW / v["path"]).stat().st_size if (_RAW / v["path"]).exists() else 0}
        for k, v in SAMPLES.items() if (_RAW / v["path"]).exists()]}


@router.get("/samples/{key}")
def download_sample(key: str, user: CurrentUser = Depends(current_user)):
    from fastapi.responses import FileResponse

    meta = SAMPLES.get(key)
    path = (_RAW / meta["path"]) if meta else None
    if not meta or not path.exists():
        raise HTTPException(404, "không có file mẫu này")
    return FileResponse(path, filename=path.name, media_type="application/octet-stream")


@router.post("/impact")
async def impact(file: UploadFile = File(...), yaml: str = Form(...),
                 year_hint: int | None = Form(None),
                 user: CurrentUser = Depends(lead_user)) -> dict:
    """Nạp file này sẽ động tới dữ liệu nào? KHÔNG ghi gì.

    Đọc CẢ file (không chỉ mẫu 500 dòng) rồi đếm theo THÁNG: bao nhiêu sự kiện
    mới, và nguồn này đang có bao nhiêu sự kiện cùng tháng. Chế độ "thay thế"
    xoá nguyên tháng, nên giao diện phải nói rõ điều đó trước khi bấm nạp.
    """
    rule = _load_rule(yaml)
    _check_key(rule)
    text = _text_from_upload(file)
    rows, _unparsed, _st = pipeline.map_rows(
        rule, split_lines(text), user.tenant_id, year_hint)
    try:
        client = pipeline.admin_client()
        months = pipeline.month_impact(rows, user.tenant_id, rule.id, client)
    except Exception as e:  # noqa: BLE001
        raise HTTPException(503, f"Không kết nối được ClickHouse: {str(e)[:200]}") from None
    replaced = sum(m["existing"] for m in months)
    new = sum(m["incoming"] for m in months)
    return {
        "source_key": rule.id, "rows": len(rows), "months": months,
        "existing_total": replaced,
        # "thay thế" xoá `existing`, ghi `incoming`; mất dữ liệu thật sự khi
        # số cũ nhiều hơn số mới.
        "replace_loses": max(0, replaced - new),
    }


@router.post("/commit")
async def commit(file: UploadFile = File(...), yaml: str = Form(...),
                 year_hint: int | None = Form(None),
                 mode: str = Form("replace"),
                 user: CurrentUser = Depends(lead_user)) -> dict:
    """Nạp thật vào ClickHouse.

    `mode=replace` (mặc định): thay thế toàn bộ THÁNG liên quan của nguồn này.
    `mode=append`: chỉ thêm sự kiện chưa có; nạp lại cùng file không nhân đôi.
    """
    if mode not in {"replace", "append"}:
        raise HTTPException(400, "mode phải là 'replace' hoặc 'append'")
    rule = _load_rule(yaml)
    _check_key(rule)
    text = _text_from_upload(file)
    log.info("mapping.commit.start tenant=%s filename=%s source=%s format=%s "
             "lines=%d year_hint=%s", user.tenant_id, file.filename or "(không tên)",
             rule.id, rule.parse.format, len(split_lines(text)), year_hint)

    try:
        client = pipeline.admin_client()
    except Exception as e:  # noqa: BLE001
        raise HTTPException(503, f"Không kết nối được ClickHouse: {str(e)[:200]}") from None

    r = pipeline.ingest(rule=rule, data=split_lines(text),
                        tenant=user.tenant_id, client=client,
                        year_hint=year_hint, input_label=file.filename or "",
                        replace_partitions=(mode == "replace"),
                        skip_existing=(mode == "append"))
    log.info("mapping.commit.result tenant=%s filename=%s source=%s ok=%s "
             "job_id=%s rows_in=%d rows_out=%d unparsed=%d parse_rate=%.4f "
             "partitions=%s blocking=%s quality=%s error=%s", user.tenant_id,
             file.filename or "(không tên)", rule.id, r.ok, r.job_id,
             r.rows_in, r.rows_out, r.rows_unparsed, r.parse_rate, r.partitions,
             r.blocking, [(q["check"], q["passed"], q["observed"]) for q in r.quality],
             r.error[:300] if r.error else "")
    if not r.ok:
        raise HTTPException(400, r.error or "nạp không thành công")

    from app.data.suggest import suggest_questions

    return {"ok": True, "source_key": rule.id,
            "suggested_questions": suggest_questions(rule),
            "rows_in": r.rows_in, "rows_out": r.rows_out,
            "rows_unparsed": r.rows_unparsed,
            "mode": mode,
            "rows_skipped_duplicate": r.rows_skipped_duplicate,
            "parse_rate": round(r.parse_rate, 4),
            "partitions_replaced": r.partitions if mode == "replace" else [],
            "quality": r.quality, "job_id": r.job_id, "drift": r.drift}


# ══════════════════════════════════════════════════════════════════════
# NỐI TỚI CSDL CÓ SẴN CỦA KHÁCH HÀNG
# ══════════════════════════════════════════════════════════════════════

class DbRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: str = Field(default="postgresql",
                      description="postgresql | clickhouse")
    dsn: str = Field(min_length=10, max_length=600)
    query: str = Field(min_length=10, max_length=20_000)
    limit: int = Field(default=500, ge=1, le=200_000)
    yaml: str = ""
    source_key: str = "nguon_csdl"
    commit: bool = False
    # "append" (mặc định): chỉ thêm sự kiện chưa có. "replace": xoá cả THÁNG
    # của nguồn rồi ghi lại. ĐÃ VẤP: trước đây luôn là replace, nên kéo "7 ngày
    # gần nhất, 500 dòng" là xoá mất mọi dữ liệu khác của nguồn trong tháng đó.
    mode: str = Field(default="append", pattern="^(append|replace)$")


def _require_lead_ingest(user: CurrentUser) -> None:
    """Nạp dữ liệu (tệp log / CSDL) và duyệt quy tắc YAML dành cho Trưởng nhóm /
    Trưởng ca SOC và Quản trị viên."""
    if not user.is_lead:
        raise HTTPException(
            403,
            "Chỉ Trưởng nhóm / Trưởng ca SOC hoặc Quản trị viên mới được nạp dữ liệu.",
        )


def _fetch(req: DbRequest) -> list[dict]:
    """Kéo dữ liệu về. CHỈ cho câu lệnh đọc.

    Kiểm "chỉ đọc" ở đây là phép lịch sự với CSDL của khách, không phải hàng
    rào bảo mật của hệ thống này: chính khách hàng cung cấp chuỗi kết nối và
    câu truy vấn, nên họ vốn đã có toàn quyền trên CSDL của mình. Chặn ở đây
    là để một lỗi gõ nhầm không xoá mất dữ liệu của họ.
    """
    q = req.query.strip().rstrip(";")
    dau = q.lstrip("(").split(None, 1)[0].lower() if q else ""
    if dau not in {"select", "with"}:
        raise HTTPException(400, "chỉ cho phép câu lệnh SELECT hoặc WITH")
    if ";" in q:
        raise HTTPException(400, "chỉ cho phép MỘT câu lệnh")
    log.info("mapping.db_fetch.start kind=%s limit=%d query_chars=%d "
             "query_hash=%s", req.kind, req.limit, len(q),
             hashlib.sha256(q.encode("utf-8")).hexdigest()[:12])

    from app.data.db_guard import (BlockedTarget, clickhouse_params,
                                   postgres_params)

    # Hàng rào SSRF: chặn máy chủ nội bộ của hệ thống và địa chỉ đặc biệt, ghim
    # IP đã kiểm (xem app/data/db_guard.py). Lỗi ở đây là lỗi CỦA NGƯỜI DÙNG
    # (400), và không lộ chi tiết mạng nội bộ ngoài thông điệp đã soạn sẵn.
    try:
        params = (postgres_params(req.dsn) if req.kind == "postgresql"
                  else clickhouse_params(req.dsn) if req.kind == "clickhouse"
                  else None)
    except BlockedTarget as e:
        log.warning("mapping.db_fetch.blocked kind=%s reason=%s", req.kind,
                    str(e)[:200])
        raise HTTPException(400, str(e)) from None

    if req.kind == "postgresql":
        import psycopg
        from psycopg.rows import dict_row
        try:
            with psycopg.connect(**params, row_factory=dict_row) as conn:
                conn.read_only = True
                cur = conn.execute(f"SELECT * FROM ({q}) AS t LIMIT {req.limit}")
                rows = [dict(r) for r in cur.fetchall()]
                log.info("mapping.db_fetch.result kind=postgresql rows=%d",
                         len(rows))
                return rows
        except Exception as e:  # noqa: BLE001
            raise HTTPException(
                400, f"Không đọc được PostgreSQL: {str(e)[:250]}") from None

    if req.kind == "clickhouse":
        import clickhouse_connect
        try:
            c = clickhouse_connect.get_client(**params)
            res = c.query(f"SELECT * FROM ({q}) AS t LIMIT {req.limit}")
            rows = [dict(zip(res.column_names, row)) for row in res.result_rows]
            log.info("mapping.db_fetch.result kind=clickhouse rows=%d", len(rows))
            return rows
        except Exception as e:  # noqa: BLE001
            raise HTTPException(
                400, f"Không đọc được ClickHouse: {str(e)[:250]}") from None

    raise HTTPException(
        400, f"chưa hỗ trợ '{req.kind}'. Hiện có: postgresql, clickhouse. "
             f"Thêm loại khác chỉ cần thêm một nhánh ở đây và một thư viện "
             f"kết nối — phần ánh xạ và kiểm duyệt không đổi.")


@router.post("/db-preview")
def db_preview(req: DbRequest,
               user: CurrentUser = Depends(lead_user)) -> dict:
    """Kéo vài trăm dòng về, dò cấu trúc, soạn quy tắc nháp.

    Giống hệt bước 1 của đường tải file — chỉ khác nguồn lấy dữ liệu. Nhờ vậy
    màn hình và các bước sau dùng lại được nguyên vẹn.
    """
    import json

    _require_lead_ingest(user)

    rows = _fetch(req)
    if not rows:
        raise HTTPException(400, "Truy vấn không trả về dòng nào.")

    sample = "\n".join(json.dumps(r, ensure_ascii=False, default=str)
                       for r in rows[:MAX_PREVIEW_LINES])
    det = detect.detect(sample)
    log.info("mapping.db_preview.result tenant=%s kind=%s source=%s rows=%d "
             "format=%s fields=%d mapped=%d unmapped=%d", user.tenant_id,
             req.kind, req.source_key, len(rows), det.format, len(det.fields),
             len(det.mapped), len(det.unmapped))
    return {
        "row_count": len(rows),
        "format": det.format,
        "fields": [
            {"name": f.name, "type": f.inferred_type,
             "fill_rate": round(f.fill_rate, 3), "samples": f.samples[:3],
             "suggested_column": f.suggested_column} for f in det.fields],
        "mapped_count": len(det.mapped),
        "unmapped_count": len(det.unmapped),
        "draft_yaml": detect.draft_yaml(det, req.source_key),
        "sample_text": sample[:20000],
    }


@router.post("/db-import")
def db_import(req: DbRequest,
              user: CurrentUser = Depends(lead_user)) -> dict:
    """Kéo dữ liệu từ CSDL của khách rồi nạp vào ClickHouse.

    `commit=false` (mặc định) là chạy thử: làm đủ mọi thứ trừ việc ghi.
    """
    import json

    _require_lead_ingest(user)

    if not req.yaml.strip():
        raise HTTPException(400, "thiếu quy tắc ánh xạ (yaml)")
    rule = _load_rule(req.yaml)
    _check_key(rule)

    rows = _fetch(req)
    if not rows:
        raise HTTPException(400, "Truy vấn không trả về dòng nào.")
    lines = [json.dumps(r, ensure_ascii=False, default=str) for r in rows]
    log.info("mapping.db_import.start tenant=%s kind=%s source=%s rows=%d "
             "commit=%s format=%s", user.tenant_id, req.kind, rule.id,
             len(rows), req.commit, rule.parse.format)

    client = None
    if req.commit:
        try:
            client = pipeline.admin_client()
        except Exception as e:  # noqa: BLE001
            raise HTTPException(503, f"Không kết nối được ClickHouse: {str(e)[:200]}") from None

    r = pipeline.ingest(rule=rule, data=lines, tenant=user.tenant_id,
                        client=client, dry_run=not req.commit,
                        input_label=f"{req.kind}:truy-vấn",
                        log_registry=req.commit,
                        replace_partitions=(req.mode == "replace"),
                        skip_existing=(req.mode == "append"))
    log.info("mapping.db_import.result tenant=%s kind=%s source=%s ok=%s "
             "rows_in=%d rows_out=%d unparsed=%d parse_rate=%.4f partitions=%s "
             "blocking=%s error=%s", user.tenant_id, req.kind, rule.id, r.ok,
             r.rows_in, r.rows_out, r.rows_unparsed, r.parse_rate, r.partitions,
             r.blocking, r.error[:300] if r.error else "")
    if not r.ok:
        raise HTTPException(400, r.error or "nạp không thành công")

    return {"ok": True, "committed": req.commit, "source_key": rule.id,
            "mode": req.mode,
            "rows_skipped_duplicate": r.rows_skipped_duplicate,
            "rows_in": r.rows_in, "rows_out": r.rows_out,
            "parse_rate": round(r.parse_rate, 4),
            "quality": r.quality, "preview": r.preview,
            "partitions_replaced": r.partitions if req.mode == "replace" else []}

"""Provisioning and authenticated ingest endpoints for endpoint collectors."""
from __future__ import annotations

import datetime as dt
import functools
import hashlib
import io
import secrets
import zipfile
import yaml
from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, Depends, Header, HTTPException
from fastapi.responses import PlainTextResponse, Response
from pydantic import BaseModel, Field

from app.api.deps import CurrentUser, current_user
from app.data import pipeline
from app.query.executor import QueryError, run_rows
from app.data.mapping import spec
from app.db.engine import connection, fetch_all, fetch_one

router = APIRouter(prefix="/api/collectors", tags=["collectors"])
SUPPORTED = {
    "sshd_auth": "Linux SSH authentication (auth.log)",
    "winsec_logon": "Windows Security logon events",
    "zeek_conn": "Zeek network connection log (conn.log)",
    "win_network": "Windows network connections (Security 5156/5157)",
}


# Phiên bản mapping tối thiểu mà giao thức agent hiện tại cần (agent gửi dòng
# đã chuẩn hoá ISO 8601 UTC kèm `aes_raw_ts`). Mapping cũ sẽ KHÔNG bóc được.
MIN_RULE_VERSION = {"sshd_auth": 2, "zeek_conn": 1, "win_network": 1}


@functools.lru_cache(maxsize=64)
def _parsed_rule(yaml_text: str) -> spec.MappingRule:
    """Parse YAML một lần cho mỗi nội dung (khoá theo chính văn bản)."""
    return spec.MappingRule.model_validate(yaml.safe_load(yaml_text))


class ProvisionRequest(BaseModel):
    source_key: str
    collector_key: str = Field(min_length=1, max_length=200)
    host_name: str = Field(min_length=1, max_length=255)
    os_name: str = Field(min_length=1, max_length=100)
    expected_interval_sec: int = Field(default=60, ge=10, le=86400)


class HeartbeatRequest(BaseModel):
    agent_version: str = Field(default="", max_length=40)
    os_name: str = Field(default="", max_length=100)
    # Lỗi cục bộ của agent (journalctl hỏng, đọc file lỗi...) — lên được giao diện.
    error: str = Field(default="", max_length=500)
    # True = agent vừa đọc + gửi trọn một chu kỳ (màn hình chờ chuyển bước "Đọc được log").
    read_ok: bool = False


class BatchRequest(BaseModel):
    events: list[dict | str] = Field(min_length=1, max_length=1000)
    agent_version: str = Field(default="", max_length=40)
    # Một lần chạy của agent (backfill hoặc một chu kỳ) — chỉ để truy vết.
    run_id: str = Field(default="", max_length=64)
    batch_id: str = Field(default="", max_length=64)


def _collector(auth: str | None):
    if not auth or not auth.startswith("Bearer "):
        raise HTTPException(401, "Thiếu bearer token collector")
    token_hash = hashlib.sha256(auth[7:].encode()).hexdigest()
    row = fetch_one(
        "SELECT c.id, c.tenant_id, c.source_id, c.status, c.collector_key, "
        "s.source_key, m.yaml_content FROM collectors c "
        "JOIN tenants t ON t.id=c.tenant_id AND t.status='active' "
        "JOIN data_sources s ON s.id=c.source_id "
        "JOIN mapping_rules m ON m.source_id=s.id AND m.status='approved' "
        "WHERE c.token_hash=%s AND c.status <> 'disabled' "
        "ORDER BY m.version DESC LIMIT 1", (token_hash,))
    if row is None:
        raise HTTPException(401, "Collector token không hợp lệ hoặc đã bị thu hồi")
    if row["status"] == "paused":
        raise HTTPException(403, "Collector đang tạm dừng")
    return row


def _check_rule_version(source_key: str, version: int) -> None:
    need = MIN_RULE_VERSION.get(source_key, 1)
    if version < need:
        raise HTTPException(
            409, f"Mapping {source_key} phiên bản {version} quá cũ (cần >= {need}); "
                 "hãy nạp lại mẫu nguồn và duyệt mapping mới")


# ── Phát agent: script cài + gói mã, để máy khách cài bằng MỘT lệnh ──────
# Công khai (không cần đăng nhập): chỉ là mã nguồn agent, không chứa bí mật.
# Token chỉ nằm trong lệnh người dùng sao chép, không bao giờ trong các file này.
COLLECTOR_DIR = Path(__file__).resolve().parents[2] / "collector"


def _script(name: str) -> str:
    text = (COLLECTOR_DIR / "install" / name).read_text(encoding="utf-8-sig")  # bỏ BOM
    return text.replace("\r\n", "\n") if name.endswith(".sh") else text


@functools.lru_cache(maxsize=1)
def _agent_zip(stamp: tuple) -> bytes:
    """Zip `collector/*.py` (gói Python `collector`). `stamp` = mtime để tự làm mới khi sửa mã."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for f in sorted(COLLECTOR_DIR.glob("*.py")):
            zf.write(f, f"collector/{f.name}")
    return buf.getvalue()


@router.get("/install.ps1", response_class=PlainTextResponse)
def install_ps1() -> PlainTextResponse:
    return PlainTextResponse(_script("install.ps1"), media_type="text/plain; charset=utf-8")


@router.get("/install.sh", response_class=PlainTextResponse)
def install_sh() -> PlainTextResponse:
    return PlainTextResponse(_script("install.sh"), media_type="text/x-shellscript; charset=utf-8")


@router.get("/agent.zip")
def agent_zip() -> Response:
    stamp = tuple((f.name, f.stat().st_mtime_ns) for f in sorted(COLLECTOR_DIR.glob("*.py")))
    return Response(_agent_zip(stamp), media_type="application/zip",
                    headers={"Content-Disposition": "attachment; filename=aes-collector.zip"})


@router.post("/provision")
def provision(req: ProvisionRequest,
              user: CurrentUser = Depends(current_user)) -> dict:
    """Tạo collector và trả token một lần; source phải có mapping được duyệt."""
    if not user.is_lead:
        raise HTTPException(403, "Chỉ Trưởng nhóm / Trưởng ca SOC hoặc Quản trị viên mới được cấp collector")
    if req.source_key not in SUPPORTED:
        raise HTTPException(400, f"source_key phải là một trong {sorted(SUPPORTED)}")
    source = fetch_one(
        "SELECT s.id, m.yaml_content FROM data_sources s JOIN mapping_rules m "
        "ON m.source_id=s.id AND m.status='approved' "
        "WHERE s.tenant_id=%s AND s.source_key=%s LIMIT 1",
        (user.tenant_id, req.source_key))
    if not source:
        raise HTTPException(409, "Nguồn chưa có mapping được duyệt; hãy nạp mẫu nguồn trước")
    _check_rule_version(req.source_key, _parsed_rule(source["yaml_content"]).version)
    token = secrets.token_urlsafe(36)
    token_hash = hashlib.sha256(token.encode()).hexdigest()
    with connection() as conn:
        row = conn.execute(
            "INSERT INTO collectors (tenant_id, source_id, collector_key, host_name, "
            "observer_host, agent_id, ingest_method, status, token_hash, os_name, "
            "expected_interval_sec) VALUES (%s,%s,%s,%s,%s,'aes-agent/0.1','agent',"
            "'active',%s,%s,%s) ON CONFLICT (tenant_id, source_id, collector_key) "
            "DO UPDATE SET host_name=EXCLUDED.host_name, observer_host=EXCLUDED.observer_host, "
            "token_hash=EXCLUDED.token_hash, os_name=EXCLUDED.os_name, status='active', "
            "last_error='', expected_interval_sec=EXCLUDED.expected_interval_sec "
            "RETURNING id",
            (user.tenant_id, source["id"], req.collector_key, req.host_name,
             req.host_name, token_hash, req.os_name, req.expected_interval_sec)).fetchone()
    return {"collector_id": row["id"], "token": token,
            "source_key": req.source_key,
            "message": "Lưu token an toàn; token sẽ không được hiển thị lại."}


# ── Mã đăng ký: một lệnh cài dùng cho nhiều máy, agent tự báo tên máy ──
ENROLL_TTL_HOURS = 24
ENROLL_MAX_USES = 100


class EnrollRequest(BaseModel):
    code: str = Field(min_length=10, max_length=200)
    # Agent gửi SHA-256 của mã máy (MachineGuid / /etc/machine-id), không gửi mã gốc.
    machine_id: str = Field(min_length=8, max_length=128, pattern=r"^[A-Za-z0-9_-]+$")
    host_name: str = Field(min_length=1, max_length=255)
    os_name: str = Field(default="", max_length=100)
    source_key: str
    agent_version: str = Field(default="", max_length=40)


class RenameRequest(BaseModel):
    host_name: str = Field(min_length=1, max_length=255)


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


@router.post("/enroll-codes")
def create_enroll_code(user: CurrentUser = Depends(current_user)) -> dict:
    """Trưởng nhóm / Trưởng ca SOC hoặc Admin tạo mã cài đặt (24 giờ, nhiều máy)."""
    if not user.is_lead:
        raise HTTPException(403, "Chỉ Trưởng nhóm / Trưởng ca SOC hoặc Quản trị viên mới được thêm máy")
    code = "aes_" + secrets.token_urlsafe(24)
    with connection() as conn:
        row = conn.execute(
            "INSERT INTO collector_enroll_codes (tenant_id, code_hash, created_by, expires_at, max_uses) "
            "VALUES (%s,%s,%s, now() + make_interval(hours => %s), %s) RETURNING id, expires_at",
            (user.tenant_id, _sha(code), user.user_id, ENROLL_TTL_HOURS, ENROLL_MAX_USES)).fetchone()
    return {"id": row["id"], "code": code, "expires_at": row["expires_at"].isoformat(),
            "max_uses": ENROLL_MAX_USES}


@router.post("/enroll")
def enroll(req: EnrollRequest) -> dict:
    """Agent đổi mã cài đặt lấy token riêng của máy.

    Cùng `machine_id` + nguồn → cùng collector (cài lại không sinh máy trùng; tên hiển thị
    người dùng đã đổi được giữ nguyên). Token cũ của máy đó hết hiệu lực.
    """
    if req.source_key not in SUPPORTED:
        raise HTTPException(400, f"source_key phải là một trong {sorted(SUPPORTED)}")
    with connection() as conn:
        code = conn.execute(
            "UPDATE collector_enroll_codes SET uses = uses + 1 WHERE code_hash=%s "
            "AND EXISTS (SELECT 1 FROM tenants t WHERE t.id=collector_enroll_codes.tenant_id "
            "AND t.status='active') AND expires_at > now() AND uses < max_uses RETURNING id, tenant_id",
            (_sha(req.code),)).fetchone()
    if code is None:
        raise HTTPException(401, "Mã cài đặt không hợp lệ hoặc đã hết hạn (24 giờ). "
                                 "Hãy bấm Tạo lệnh cài trên trang Thu log liên tục để lấy lệnh mới.")
    tenant = code["tenant_id"]
    source = fetch_one(
        "SELECT s.id, m.yaml_content FROM data_sources s JOIN mapping_rules m "
        "ON m.source_id=s.id AND m.status='approved' "
        "WHERE s.tenant_id=%s AND s.source_key=%s ORDER BY m.version DESC LIMIT 1",
        (tenant, req.source_key))
    if not source:
        raise HTTPException(409, f"Hệ thống chưa sẵn sàng nhận log {SUPPORTED[req.source_key]} "
                                 "(chưa có mapping được duyệt). Hãy báo quản trị viên.")
    _check_rule_version(req.source_key, _parsed_rule(source["yaml_content"]).version)
    token = secrets.token_urlsafe(36)
    key = f"m-{req.machine_id[:24]}"
    with connection() as conn:
        row = conn.execute(
            "INSERT INTO collectors (tenant_id, source_id, collector_key, host_name, "
            "observer_host, agent_id, ingest_method, status, token_hash, os_name, "
            "expected_interval_sec, machine_id, agent_version, enroll_code_id) "
            "VALUES (%s,%s,%s,%s,%s,%s,'agent','active',%s,%s,60,%s,%s,%s) "
            "ON CONFLICT (tenant_id, source_id, collector_key) DO UPDATE SET "
            "token_hash=EXCLUDED.token_hash, os_name=EXCLUDED.os_name, status='active', "
            "observer_host=EXCLUDED.observer_host, last_error='', agent_version=EXCLUDED.agent_version, "
            "enroll_code_id=EXCLUDED.enroll_code_id, last_read_ok_at=NULL "
            "RETURNING id, host_name",
            (tenant, source["id"], key, req.host_name, req.host_name,
             f"aes-agent/{req.agent_version or '0'}", _sha(token), req.os_name,
             req.machine_id, req.agent_version, code["id"])).fetchone()
    return {"collector_id": row["id"], "token": token, "host_name": row["host_name"]}


def _is_online(seen, expected_interval_sec) -> bool:
    if not seen:
        return False
    if seen.tzinfo is None:
        seen = seen.replace(tzinfo=timezone.utc)
    threshold = max(90, (expected_interval_sec or 60) * 3)
    return (datetime.now(timezone.utc) - seen).total_seconds() <= threshold


@router.get("")
def list_collectors(user: CurrentUser = Depends(current_user)) -> dict:
    rows = fetch_all(
        "SELECT c.id,s.source_key,c.collector_key,c.host_name,c.observer_host,c.os_name,c.status,"
        "c.last_seen_at,c.last_event_at,c.last_batch_at,c.events_total,"
        "c.expected_interval_sec,c.agent_version,c.last_error,c.last_error_at,"
        "c.enroll_code_id,c.last_read_ok_at "
        "FROM collectors c JOIN data_sources s ON s.id=c.source_id "
        "WHERE c.tenant_id=%s AND c.ingest_method='agent' ORDER BY c.id DESC",
        (user.tenant_id,))
    items = []
    for r in rows:
        online = _is_online(r["last_seen_at"], r["expected_interval_sec"])
        # paused/disabled là ý của quản trị viên — không bị che bởi online/offline.
        state = r["status"] if r["status"] in {"paused", "disabled"} else (
            "online" if online else "offline")
        items.append({**dict(r), "online": online, "status": state,
                      **{k: (r[k].isoformat() if r[k] else None)
                         for k in ("last_seen_at", "last_event_at", "last_batch_at",
                                   "last_error_at", "last_read_ok_at")}})
    return {"items": items}


@router.get("/{collector_id}/batches")
def collector_batches(collector_id: int, user: CurrentUser = Depends(current_user)) -> dict:
    rows = fetch_all(
        "SELECT j.id, j.input_path, j.rows_in, j.rows_out, j.rows_unparsed, "
        "j.parse_rate, j.status, j.error, j.started_at, j.finished_at, "
        "j.event_breakdown "
        "FROM ingest_jobs j JOIN collectors c ON c.id=j.collector_id "
        "WHERE j.tenant_id=%s AND c.id=%s AND c.tenant_id=%s "
        "ORDER BY j.started_at DESC LIMIT 20",
        (user.tenant_id, collector_id, user.tenant_id))
    items = []
    for row in rows:
        item = dict(row)
        for key in ("started_at", "finished_at"):
            item[key] = item[key].isoformat() if item[key] else None
        item["parse_rate"] = float(item["parse_rate"]) if item["parse_rate"] is not None else None
        item["event_breakdown"] = item.get("event_breakdown") or {}
        items.append(item)
    # Tổng hợp dữ liệu đã được nạp trước đây, không chỉ các batch có breakdown
    # mới. Query chạy bằng tài khoản explorer riêng của tenant và chỉ trả nhóm đếm.
    quote = lambda value: "'" + str(value).replace(chr(92), chr(92) * 2).replace(chr(39), chr(92) + chr(39)) + "'"
    sql = (
        "SELECT event_category, event_action, event_outcome, event_code, "
        "auth_failure_reason, count() AS event_count "
        "FROM soc.soc_unified_events WHERE tenant_id = " + quote(user.tenant_id) +
        " AND collector_id = " + quote(collector_id) +
        " GROUP BY event_category, event_action, event_outcome, event_code, "
        "auth_failure_reason ORDER BY event_count DESC"
    )
    try:
        result = run_rows(sql, user.tenant_id)
        col = {name: i for i, name in enumerate(result.columns)}
        overall_scope = {"authentication": 0, "authentication_context": 0,
                         "outside_authentication": 0, "unclassified": 0}
        overall_groups = []
        overall_rows = 0
        for values in result.rows:
            group = {name: values[i] for name, i in col.items()}
            count = int(group.pop("event_count") or 0)
            classification = pipeline.classify_event_scope(
                group.get("event_category"), group.get("event_action"),
                group.get("event_outcome"))
            group.update(classification=classification, count=count)
            overall_scope[classification] += count
            overall_rows += count
            overall_groups.append(group)
        overall = {"available": True, "rows": overall_rows,
                   "classification_policy": "auth_core_v1",
                   "scope": overall_scope, "groups": overall_groups}
    except QueryError as exc:
        overall = {"available": False, "error": str(exc)}
    return {"items": items, "overall_breakdown": overall}


@router.get("/{collector_id}/events")
def collector_events(collector_id: int, limit: int = 50,
                     user: CurrentUser = Depends(current_user)) -> dict:
    """Trả các sự kiện gần nhất của collector để xem live tail ngay trên UI."""
    exists = fetch_one(
        "SELECT id FROM collectors WHERE id=%s AND tenant_id=%s",
        (collector_id, user.tenant_id))
    if exists is None:
        raise HTTPException(404, "Không tìm thấy collector")
    safe_limit = max(1, min(int(limit), 200))
    quote = lambda value: "'" + str(value).replace(chr(92), chr(92) * 2).replace(chr(39), chr(92) + chr(39)) + "'"
    sql = (
        "SELECT timestamp, event_category, event_action, event_outcome, event_code, "
        "user_name, auth_failure_reason, source_ip, source_port, destination_ip, "
        "destination_port, network_transport, network_connection_state, process_name, message "
        "FROM soc.soc_unified_events WHERE tenant_id = " + quote(user.tenant_id) +
        " AND collector_id = " + quote(collector_id) +
        f" ORDER BY timestamp DESC LIMIT {safe_limit}"
    )
    try:
        result = run_rows(sql, user.tenant_id)
        cols = result.columns
        items = []
        for values in result.rows:
            row = {}
            for i, name in enumerate(cols):
                val = values[i]
                if hasattr(val, "isoformat"):
                    row[name] = (val.replace(tzinfo=timezone.utc).isoformat()
                                 if getattr(val, "tzinfo", None) is None else val.isoformat())
                elif val is None:
                    row[name] = ""
                else:
                    row[name] = str(val)
            items.append(row)
        return {"available": True, "items": items}
    except QueryError as exc:
        return {"available": False, "items": [], "error": str(exc)}


def _lead_collector(collector_id: int, user: CurrentUser):
    if not user.is_lead:
        raise HTTPException(403, "Chỉ Trưởng nhóm / Trưởng ca SOC hoặc Quản trị viên mới được thao tác collector")
    row = fetch_one("SELECT id, status FROM collectors WHERE id=%s AND tenant_id=%s "
                    "AND ingest_method='agent'", (collector_id, user.tenant_id))
    if row is None:
        raise HTTPException(404, "Không tìm thấy collector")
    return row


@router.patch("/{collector_id}")
def rename(collector_id: int, req: RenameRequest,
           user: CurrentUser = Depends(current_user)) -> dict:
    """Đổi tên hiển thị; cài lại agent không ghi đè tên này."""
    _lead_collector(collector_id, user)
    name = req.host_name.strip()
    if not name:
        raise HTTPException(422, "Tên máy không được để trống")
    with connection() as conn:
        conn.execute("UPDATE collectors SET host_name=%s WHERE id=%s", (name, collector_id))
    return {"ok": True, "host_name": name}


@router.post("/{collector_id}/pause")
def pause(collector_id: int, user: CurrentUser = Depends(current_user)) -> dict:
    _lead_collector(collector_id, user)
    with connection() as conn:
        conn.execute("UPDATE collectors SET status='paused' WHERE id=%s "
                     "AND status <> 'disabled'", (collector_id,))
    return {"ok": True, "status": "paused"}


@router.post("/{collector_id}/resume")
def resume(collector_id: int, user: CurrentUser = Depends(current_user)) -> dict:
    _lead_collector(collector_id, user)
    with connection() as conn:
        conn.execute("UPDATE collectors SET status='active' WHERE id=%s "
                     "AND status='paused'", (collector_id,))
    return {"ok": True, "status": "active"}


@router.post("/{collector_id}/revoke")
def revoke(collector_id: int, user: CurrentUser = Depends(current_user)) -> dict:
    """Thu hồi vĩnh viễn: xoá băm token, agent nhận 401. Muốn dùng lại phải cấp mới."""
    _lead_collector(collector_id, user)
    with connection() as conn:
        conn.execute("UPDATE collectors SET status='disabled', token_hash=NULL "
                     "WHERE id=%s", (collector_id,))
    return {"ok": True, "status": "disabled"}


@router.post("/{collector_id}/rotate-token")
def rotate_token(collector_id: int, user: CurrentUser = Depends(current_user)) -> dict:
    """Đổi token (token cũ hết hiệu lực ngay); trả token mới một lần."""
    row = _lead_collector(collector_id, user)
    if row["status"] == "disabled":
        raise HTTPException(409, "Collector đã bị thu hồi; hãy cấp mới")
    token = secrets.token_urlsafe(36)
    with connection() as conn:
        conn.execute("UPDATE collectors SET token_hash=%s WHERE id=%s",
                     (hashlib.sha256(token.encode()).hexdigest(), collector_id))
    return {"collector_id": collector_id, "token": token,
            "message": "Lưu token an toàn; token sẽ không được hiển thị lại."}


@router.post("/heartbeat")
def heartbeat(req: HeartbeatRequest, authorization: str | None = Header(default=None)) -> dict:
    c = _collector(authorization)
    # KHÔNG xoá last_error ở đây — lỗi chỉ được xoá khi có lô thành công
    # (registry.update_agent_collector). Lỗi do agent báo thì ghi lại.
    # read_ok: cả chu kỳ đọc + gửi đã chạy trọn → lỗi cũ không còn đúng, xoá được.
    with connection() as conn:
        conn.execute(
            "UPDATE collectors SET last_seen_at=now(), status='active', "
            "agent_version=%s, os_name=coalesce(nullif(%s,''),os_name), "
            "last_error=CASE WHEN %s <> '' THEN %s WHEN %s THEN '' ELSE last_error END, "
            "last_error_at=CASE WHEN %s <> '' THEN now() ELSE last_error_at END, "
            "last_read_ok_at=CASE WHEN %s THEN now() ELSE last_read_ok_at END "
            "WHERE id=%s",
            (req.agent_version, req.os_name, req.error, req.error, req.read_ok,
             req.error, req.read_ok, c["id"]))
    return {"ok": True, "collector_id": c["id"]}


def _check_event_types(rule: spec.MappingRule, events: list) -> None:
    want_text = rule.parse.format in {"text", "csv", "tsv", "xml"}
    for n, e in enumerate(events):
        if want_text != isinstance(e, str):
            raise HTTPException(
                422, f"events[{n}] phải là {'chuỗi' if want_text else 'đối tượng JSON'} "
                     f"với mapping định dạng '{rule.parse.format}'")


@router.post("/batch")
def ingest_batch(req: BatchRequest, authorization: str | None = Header(default=None)) -> dict:
    c = _collector(authorization)
    rule = _parsed_rule(c["yaml_content"])
    _check_rule_version(c["source_key"], rule.version)   # `version:` trong YAML, không phải số hàng DB
    _check_event_types(rule, req.events)
    # MỘT lần gọi = MỘT ingest_job (theo nguồn/lần chạy), không phải một job
    # cho từng bản ghi. `run_id` + `batch_id` ghi vào input_path để truy vết.
    label = f"agent:{c['collector_key']}"
    if req.run_id:
        label += f" run={req.run_id}"
    if req.batch_id:
        label += f" batch={req.batch_id}"
    try:
        result = pipeline.ingest(
            rule=rule, data=req.events, tenant=c["tenant_id"],
            client=pipeline.admin_client(), input_label=label,
            rule_text=c["yaml_content"], log_registry=True,
            replace_partitions=False, collector_id=c["id"],
            enforce_quality=False, skip_existing=True,
            agent_id=f"aes-agent/{req.agent_version or '0.1'}",
            year_hint=dt.datetime.now(dt.timezone.utc).year)
    except Exception as exc:
        with connection() as conn:
            conn.execute("UPDATE collectors SET last_seen_at=now(),last_error=%s,"
                         "last_error_at=now() WHERE id=%s", (str(exc)[:500], c["id"]))
        raise HTTPException(500, "Ingest batch failed") from exc
    if not result.ok:
        with connection() as conn:
            conn.execute("UPDATE collectors SET last_error=%s,last_error_at=now() "
                         "WHERE id=%s", ((result.error or "ingest failed")[:500], c["id"]))
        raise HTTPException(422, {"message": result.error, "blocking": result.blocking})
    return {"ok": True, "accepted": result.rows_out, "unparsed": result.rows_unparsed,
            "duplicates": getattr(result, "rows_skipped_duplicate", 0),
            "event_breakdown": result.event_breakdown,
            "job_id": result.job_id}

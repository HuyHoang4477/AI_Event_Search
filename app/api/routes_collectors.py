"""Provisioning and authenticated ingest endpoints for endpoint collectors."""
from __future__ import annotations

import datetime as dt
import functools
import hashlib
import secrets
import yaml
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, Field

from app.api.deps import CurrentUser, current_user
from app.data import pipeline
from app.data.mapping import spec
from app.db.engine import connection, fetch_all, fetch_one

router = APIRouter(prefix="/api/collectors", tags=["collectors"])
SUPPORTED = {
    "sshd_auth": "Linux SSH authentication (auth.log)",
    "winsec_logon": "Windows Security logon events",
}


# Phiên bản mapping tối thiểu mà giao thức agent hiện tại cần (agent gửi dòng
# đã chuẩn hoá ISO 8601 UTC kèm `aes_raw_ts`). Mapping cũ sẽ KHÔNG bóc được.
MIN_RULE_VERSION = {"sshd_auth": 2}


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


@router.post("/provision")
def provision(req: ProvisionRequest,
              user: CurrentUser = Depends(current_user)) -> dict:
    """Tạo collector và trả token một lần; source phải có mapping được duyệt."""
    if user.role != "admin":
        raise HTTPException(403, "Chỉ quản trị viên mới được cấp collector")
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
        "SELECT c.id,s.source_key,c.collector_key,c.host_name,c.os_name,c.status,"
        "c.last_seen_at,c.last_event_at,c.last_batch_at,c.events_total,"
        "c.expected_interval_sec,c.agent_version,c.last_error,c.last_error_at "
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
                         for k in ("last_seen_at", "last_event_at",
                                   "last_batch_at", "last_error_at")}})
    return {"items": items}


def _admin_collector(collector_id: int, user: CurrentUser):
    if user.role != "admin":
        raise HTTPException(403, "Chỉ quản trị viên mới được thao tác collector")
    row = fetch_one("SELECT id, status FROM collectors WHERE id=%s AND tenant_id=%s "
                    "AND ingest_method='agent'", (collector_id, user.tenant_id))
    if row is None:
        raise HTTPException(404, "Không tìm thấy collector")
    return row


@router.post("/{collector_id}/pause")
def pause(collector_id: int, user: CurrentUser = Depends(current_user)) -> dict:
    _admin_collector(collector_id, user)
    with connection() as conn:
        conn.execute("UPDATE collectors SET status='paused' WHERE id=%s "
                     "AND status <> 'disabled'", (collector_id,))
    return {"ok": True, "status": "paused"}


@router.post("/{collector_id}/resume")
def resume(collector_id: int, user: CurrentUser = Depends(current_user)) -> dict:
    _admin_collector(collector_id, user)
    with connection() as conn:
        conn.execute("UPDATE collectors SET status='active' WHERE id=%s "
                     "AND status='paused'", (collector_id,))
    return {"ok": True, "status": "active"}


@router.post("/{collector_id}/revoke")
def revoke(collector_id: int, user: CurrentUser = Depends(current_user)) -> dict:
    """Thu hồi vĩnh viễn: xoá băm token, agent nhận 401. Muốn dùng lại phải cấp mới."""
    _admin_collector(collector_id, user)
    with connection() as conn:
        conn.execute("UPDATE collectors SET status='disabled', token_hash=NULL "
                     "WHERE id=%s", (collector_id,))
    return {"ok": True, "status": "disabled"}


@router.post("/{collector_id}/rotate-token")
def rotate_token(collector_id: int, user: CurrentUser = Depends(current_user)) -> dict:
    """Đổi token (token cũ hết hiệu lực ngay); trả token mới một lần."""
    row = _admin_collector(collector_id, user)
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
    with connection() as conn:
        conn.execute(
            "UPDATE collectors SET last_seen_at=now(), status='active', "
            "agent_version=%s, os_name=coalesce(nullif(%s,''),os_name), "
            "last_error=CASE WHEN %s <> '' THEN %s ELSE last_error END, "
            "last_error_at=CASE WHEN %s <> '' THEN now() ELSE last_error_at END "
            "WHERE id=%s",
            (req.agent_version, req.os_name, req.error, req.error, req.error, c["id"]))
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
            "job_id": result.job_id}

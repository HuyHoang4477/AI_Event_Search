"""Provisioning and authenticated ingest endpoints for endpoint collectors."""
from __future__ import annotations

import datetime as dt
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


class ProvisionRequest(BaseModel):
    source_key: str
    collector_key: str = Field(min_length=1, max_length=200)
    host_name: str = Field(min_length=1, max_length=255)
    os_name: str = Field(min_length=1, max_length=100)
    expected_interval_sec: int = Field(default=60, ge=10, le=86400)


class HeartbeatRequest(BaseModel):
    agent_version: str = Field(default="", max_length=40)
    os_name: str = Field(default="", max_length=100)


class BatchRequest(BaseModel):
    events: list[dict | str] = Field(min_length=1, max_length=1000)
    agent_version: str = Field(default="", max_length=40)


def _collector(auth: str | None):
    if not auth or not auth.startswith("Bearer "):
        raise HTTPException(401, "Thiếu bearer token collector")
    token_hash = hashlib.sha256(auth[7:].encode()).hexdigest()
    row = fetch_one(
        "SELECT c.id, c.tenant_id, c.source_id, s.source_key, "
        "m.yaml_content FROM collectors c "
        "JOIN data_sources s ON s.id=c.source_id "
        "JOIN mapping_rules m ON m.source_id=s.id AND m.status='approved' "
        "WHERE c.token_hash=%s AND c.status <> 'disabled'", (token_hash,))
    if row is None:
        raise HTTPException(401, "Collector token không hợp lệ hoặc đã bị thu hồi")
    return row


@router.post("/provision")
def provision(req: ProvisionRequest,
              user: CurrentUser = Depends(current_user)) -> dict:
    """Tạo collector và trả token một lần; source phải có mapping được duyệt."""
    if user.role != "admin":
        raise HTTPException(403, "Chỉ quản trị viên mới được cấp collector")
    if req.source_key not in SUPPORTED:
        raise HTTPException(400, f"source_key phải là một trong {sorted(SUPPORTED)}")
    source = fetch_one(
        "SELECT s.id FROM data_sources s JOIN mapping_rules m "
        "ON m.source_id=s.id AND m.status='approved' "
        "WHERE s.tenant_id=%s AND s.source_key=%s LIMIT 1",
        (user.tenant_id, req.source_key))
    if not source:
        raise HTTPException(409, "Nguồn chưa có mapping được duyệt; hãy nạp mẫu nguồn trước")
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


@router.get("")
def list_collectors(user: CurrentUser = Depends(current_user)) -> dict:
    rows = fetch_all(
        "SELECT c.id,s.source_key,c.collector_key,c.host_name,c.os_name,c.status,"
        "c.last_seen_at,c.last_event_at,c.events_total,c.expected_interval_sec,"
        "c.agent_version,c.last_error FROM collectors c JOIN data_sources s ON s.id=c.source_id "
        "WHERE c.tenant_id=%s AND c.ingest_method='agent' ORDER BY c.id DESC",
        (user.tenant_id,))
    now = datetime.now(timezone.utc)
    items = []
    for r in rows:
        seen = r["last_seen_at"]
        threshold = max(90, (r["expected_interval_sec"] or 60) * 3)
        online = bool(seen and (now - seen.replace(tzinfo=timezone.utc)
                                if seen.tzinfo is None else now - seen).total_seconds() <= threshold)
        items.append({**dict(r), "online": online,
                      "status": "online" if online else "offline",
                      "last_seen_at": seen.isoformat() if seen else None,
                      "last_event_at": r["last_event_at"].isoformat() if r["last_event_at"] else None})
    return {"items": items}


@router.post("/heartbeat")
def heartbeat(req: HeartbeatRequest, authorization: str | None = Header(default=None)) -> dict:
    c = _collector(authorization)
    with connection() as conn:
        conn.execute("UPDATE collectors SET last_seen_at=now(), status='active', "
                     "agent_version=%s, os_name=coalesce(nullif(%s,''),os_name), last_error='' "
                     "WHERE id=%s", (req.agent_version, req.os_name, c["id"]))
    return {"ok": True, "collector_id": c["id"]}


@router.post("/batch")
def ingest_batch(req: BatchRequest, authorization: str | None = Header(default=None)) -> dict:
    c = _collector(authorization)
    rule = spec.MappingRule.model_validate(yaml.safe_load(c["yaml_content"]))
    try:
        result = pipeline.ingest(
            rule=rule, data=req.events, tenant=c["tenant_id"],
            client=pipeline.admin_client(), input_label=f"agent:{c['collector_key']}",
            rule_text=c["yaml_content"], log_registry=True,
            replace_partitions=False, collector_id=c["id"],
            enforce_quality=False, year_hint=dt.datetime.now(dt.timezone.utc).year)
    except Exception as exc:
        with connection() as conn:
            conn.execute("UPDATE collectors SET last_seen_at=now(),last_error=%s WHERE id=%s",
                         (str(exc)[:500], c["id"]))
        raise HTTPException(500, "Ingest batch failed") from exc
    if not result.ok:
        raise HTTPException(422, {"message": result.error, "blocking": result.blocking})
    return {"ok": True, "accepted": result.rows_out, "unparsed": result.rows_unparsed,
            "job_id": result.job_id}

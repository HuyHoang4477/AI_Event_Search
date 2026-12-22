"""Xem DONG LOG THO — chi cho CON NGUOI (muc 8C cua ke hoach).

Ba duong, deu chay bang tai khoan soc_explorer_* chu khong phai soc_ai_*:

    POST /api/runs/{id}/drilldown   dao sau tu mot dong ket qua tong hop
    POST /api/events/search         loc co cau truc, nguoi dung bam chon
    GET  /api/events/{event_id}     chi tiet mot su kien + ban ghi goc

Ranh gioi o muc 8C: dong log tho toi TRINH DUYET cua chuyen vien thi duoc;
toi MO HINH NGON NGU thi khong. Ket qua cua ba diem cuoi nay KHONG BAO GIO
di vao prompt — `RowResult` khong co duong nao toi `to_llm_context()`.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import logging

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from app.agents import store
from app.api.deps import CurrentUser, current_user
from app.config import settings
from app.query.catalog import get_catalog
from app.query.executor import QueryError, run_rows

router = APIRouter(prefix="/api", tags=["events"])
log = logging.getLogger("aes.investigation")

# Cot tra ve khi xem dong tho. Co `message` va `raw_source` — dung, vi day la
# duong danh cho con nguoi.
ROW_COLUMNS = [
    "event_id", "timestamp", "source_system", "event_category", "event_action",
    "event_outcome", "host_name", "user_name", "auth_failure_reason",
    "source_ip", "source_port", "destination_ip", "destination_port",
    "network_protocol", "process_name", "http_method",
    "http_response_status_code", "url_path", "message",
]


class DrilldownRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    row: dict[str, object] = Field(description="mot dong tu bang ket qua")
    limit: int = Field(default=50, ge=1, le=500)


class SearchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    filters: list[dict] = Field(default_factory=list, max_length=10)
    start: dt.datetime | None = None
    end: dt.datetime | None = None
    limit: int = Field(default=50, ge=1, le=500)


def _as_objects(r) -> list[dict]:
    """Doi [cot] + [[gia tri]] thanh [{cot: gia tri}].

    Hop dong API (muc 8C.6) noi `items` la danh sach OBJECT, va
    `GET /api/events/{id}` ngay ben duoi cung tra object. Tra mang o hai diem
    cuoi con lai thi frontend phai tu ghep — mot buoc thua, va la mot cho de
    lech thu tu cot ma khong ai phat hien.

    Van giu `columns` rieng: no la THU TU cot de ve tieu de bang.
    """
    return [dict(zip(r.columns, row)) for row in r.rows]


def _quote(v: object) -> str:
    return "'" + str(v).replace("\\", "\\\\").replace("'", "''") + "'"


@router.post("/runs/{run_id}/drilldown")
def drilldown(run_id: str, req: DrilldownRequest,
              user: CurrentUser = Depends(current_user)) -> dict:
    """Tu mot dong ket qua tong hop -> cac dong log tao ra con so do.

    TAT DINH, khong goi AI: moi dong trong bang tong hop tuong ung dung voi mot
    bo dieu kien loc, suy ra duoc bang mot ham thuan.
    """
    s = store.load_run(run_id, user.tenant_id)
    if s is None or not s.ir:
        raise HTTPException(404, "khong co luot chay nay")
    if s.user_id is not None and s.user_id != user.user_id and not user.is_lead:
        raise HTTPException(
            403,
            "Chỉ Trưởng nhóm / Trưởng ca SOC hoặc Quản trị viên mới được đào sâu phiên điều tra của thành viên khác.",
        )

    cat = get_catalog()
    ir = s.ir
    table = ir.get("table", "soc_unified_events")
    conds: list[str] = []

    # Giu nguyen bo loc goc cua phieu.
    for f in ir.get("filters") or []:
        col = cat.column("soc_unified_events", f["field"])
        if col is None or f.get("op") != "eq":
            continue
        conds.append(f'{f["field"]} = {_quote(f["value"])}')

    # Them dieu kien cua DONG DUOC BAM.
    for dim in ir.get("dimensions") or []:
        if dim not in req.row:
            continue
        col = cat.column("soc_unified_events", dim)
        if col is None:
            continue
        v = req.row[dim]
        if "IPv4" in col.ch_type or "IPv6" in col.ch_type:
            conds.append(f"{dim} = toIPv6({_quote(v)})")
        else:
            conds.append(f"{dim} = {_quote(v)}")

    # Bang dem san chi co (source_ip, host_name) — bo sung dieu kien loai su
    # kien de dao sau ve dung nhom.
    if table == "v_auth_1m":
        conds.append("event_category = 'authentication'")
    elif table == "v_scan_1m":
        conds.append("event_category IN ('network','web')")

    t0, t1 = _window(ir)
    where = " AND ".join([
        f"timestamp BETWEEN '{t0:%Y-%m-%d %H:%M:%S}' AND '{t1:%Y-%m-%d %H:%M:%S}'",
        f"tenant_id = {_quote(user.tenant_id)}",
        *conds,
    ])
    sql = (f"SELECT {', '.join(ROW_COLUMNS)} FROM soc.soc_unified_events "
           f"WHERE {where} ORDER BY timestamp DESC LIMIT {req.limit}")

    try:
        r = run_rows(sql, user.tenant_id)
    except QueryError as e:
        raise HTTPException(400, str(e)) from None

    store.write_audit(tenant_id=user.tenant_id, user_id=user.user_id,
                      run_id=run_id, action="drilldown", sql_executed=sql,
                      row_count=r.row_count)
    log.info("investigation.drilldown run=%s tenant=%s filters=%d limit=%d "
             "rows=%d", run_id, user.tenant_id, len(conds), req.limit,
             r.row_count)
    return {"sql": sql, "columns": r.columns, "items": _as_objects(r),
            "row_count": r.row_count}


@router.post("/events/search")
def search(req: SearchRequest,
           user: CurrentUser = Depends(current_user)) -> dict:
    """Loc co cau truc do NGUOI DUNG bam chon — khong qua phieu, khong co AI.

    Vi vay no duoc tra ve dong tho.
    """
    cat = get_catalog()
    conds = [f"tenant_id = {_quote(user.tenant_id)}"]

    for f in req.filters:
        field, op, value = f.get("field"), f.get("op"), f.get("value")
        col = cat.column("soc_unified_events", field or "")
        if col is None:
            raise HTTPException(400, f"khong co cot '{field}'")
        if op == "eq":
            conds.append(f"{field} = {_quote(value)}")
        elif op == "contains":
            conds.append(
                f"positionCaseInsensitive({field}, {_quote(value)}) > 0")
        else:
            raise HTTPException(400, f"phep loc '{op}' chua ho tro")

    if req.start and req.end:
        conds.append(f"timestamp BETWEEN '{req.start:%Y-%m-%d %H:%M:%S}' "
                     f"AND '{req.end:%Y-%m-%d %H:%M:%S}'")

    sql = (f"SELECT {', '.join(ROW_COLUMNS)} FROM soc.soc_unified_events "
           f"WHERE {' AND '.join(conds)} ORDER BY timestamp DESC "
           f"LIMIT {req.limit}")
    try:
        r = run_rows(sql, user.tenant_id)
    except QueryError as e:
        raise HTTPException(400, str(e)) from None

    store.write_audit(tenant_id=user.tenant_id, user_id=user.user_id,
                      run_id=None, action="search", sql_executed=sql,
                      row_count=r.row_count)
    log.info("investigation.event_search tenant=%s filters=%d limit=%d "
             "rows=%d", user.tenant_id, len(req.filters), req.limit,
             r.row_count)
    return {"sql": sql, "columns": r.columns, "items": _as_objects(r),
            "row_count": r.row_count}


@router.get("/events/{event_id}")
def get_event(event_id: str,
              user: CurrentUser = Depends(current_user)) -> dict:
    """Chi tiet mot su kien + ban ghi GOC tu soc.event_raw."""
    sql = (f"SELECT * FROM soc.soc_unified_events "
           f"WHERE event_id = {_quote(event_id)} "
           f"AND tenant_id = {_quote(user.tenant_id)} LIMIT 1")
    try:
        r = run_rows(sql, user.tenant_id)
        raw = run_rows(
            f"SELECT raw_source FROM soc.event_raw "
            f"WHERE event_id = {_quote(event_id)} LIMIT 1", user.tenant_id)
    except QueryError as e:
        raise HTTPException(400, str(e)) from None

    if not r.rows:
        raise HTTPException(404, "khong co su kien nay")
    log.info("investigation.event_detail tenant=%s event_id_hash=%s raw=%s",
             user.tenant_id,
             hashlib.sha256(event_id.encode("utf-8")).hexdigest()[:12],
             bool(raw.rows))
    return {
        "event": dict(zip(r.columns, r.rows[0])),
        "raw_source": raw.rows[0][0] if raw.rows else None,
    }


def _window(ir: dict) -> tuple[dt.datetime, dt.datetime]:
    from app.query.compiler import resolve_window
    from app.query.ir import QueryIR
    from app.query.executor import data_max_timestamp

    now = dt.datetime.now(dt.timezone.utc)
    if settings.time_anchor_mode == "data_max":
        try:
            now = data_max_timestamp(ir.get("_tenant", "acme"))
        except Exception:  # noqa: BLE001
            pass
    try:
        return resolve_window(QueryIR.model_validate(ir), now)
    except Exception:  # noqa: BLE001
        return now - dt.timedelta(days=1), now

"""AI Event Search — API backend.

    uv run uvicorn app.main:app --reload

Hai đường truy cập dữ liệu, cố tình TÁCH HẲN nhau:

    /api/chat, /api/runs/*      tác tử — CHỈ số liệu tổng hợp
                                chạy bằng tài khoản soc_ai_<khách hàng>

    /api/events/*, drilldown    con người — xem được dòng log thô
                                chạy bằng tài khoản soc_explorer_<khách hàng>

Dòng log thô tới trình duyệt chuyên viên không phải rò rỉ; dòng log thô tới mô
hình ngôn ngữ mới là. Đó là toàn bộ sự phân biệt ở mục 8C của kế hoạch.
"""

from __future__ import annotations

import datetime as _dt
import logging
import os

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api import (routes_auth, routes_chat, routes_dashboard,
                     routes_events, routes_ingest, routes_mapping,
                     routes_meta, routes_sources)
from app.config import settings
from app.api import routes_identity
from app.api import routes_companies, routes_users
from app.api import routes_collectors, routes_ml, routes_reports
from app.llm.base import LLMUnavailable
from app.query.executor import QueryError
from app.query.results import PrivacyViolation

log = logging.getLogger("aes")
log.setLevel(os.getenv("LOG_LEVEL", "INFO").upper())
if not log.handlers:
    _handler = logging.StreamHandler()
    _handler.setFormatter(logging.Formatter(
        "%(asctime)s %(levelname)s %(name)s: %(message)s"))
    log.addHandler(_handler)
log.propagate = False

# Mốc khởi động — giúp phân biệt tiến trình mới với tiến trình cũ còn sót.
_KHOI_DONG = _dt.datetime.now(_dt.timezone.utc).isoformat(timespec="seconds")

app = FastAPI(
    title="AI Event Search",
    version="0.2.0",
    description="Trợ lý AI đa tác tử hỗ trợ truy vấn và phân tích sự kiện ATTT",
)

app.add_middleware(
    CORSMiddleware,
    # Cả `localhost` LẪN `127.0.0.1`: trình duyệt coi hai cái này là hai nguồn
    # KHÁC NHAU cho CORS, dù chúng trỏ về cùng một máy. Chỉ khai một cái thì
    # mở giao diện bằng địa chỉ kia sẽ bị chặn, và thông báo lỗi của trình
    # duyệt không nói rõ vì sao.
    allow_origins=settings.auth_frontend_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(routes_auth.router)
app.include_router(routes_identity.router)
app.include_router(routes_users.router)
app.include_router(routes_companies.router)
app.include_router(routes_meta.router)
app.include_router(routes_chat.router)
app.include_router(routes_events.router)
app.include_router(routes_sources.router)
app.include_router(routes_ingest.router)
app.include_router(routes_mapping.router)
app.include_router(routes_dashboard.router)
app.include_router(routes_ml.router)
app.include_router(routes_collectors.router)
app.include_router(routes_reports.router)


@app.middleware("http")
async def auth_privacy_headers(request: Request, call_next):
    response = await call_next(request)
    if request.url.path.startswith(("/api/auth/", "/api/platform/")):
        response.headers["Cache-Control"] = "no-store"
        response.headers["Referrer-Policy"] = "no-referrer"
    return response


# ══════════════════════════════════════════════════════════════════════
# Khuôn lỗi thống nhất (mục 11.1 của kế hoạch)
# ══════════════════════════════════════════════════════════════════════

def _err(code: str, message: str, status: int, **extra) -> JSONResponse:
    return JSONResponse(status_code=status,
                        content={"error": {"code": code, "message": message,
                                           **extra}})


@app.exception_handler(LLMUnavailable)
def _llm_down(_: Request, e: LLMUnavailable) -> JSONResponse:
    """Frontend bắt mã này để chuyển sang chế độ thủ công.

    Đúng kịch bản Demo 3 trong đề cương, và `searchWithFallback` bên frontend
    đã viết sẵn logic đó.
    """
    return _err("LLM_UNAVAILABLE", str(e)[:300], 503)


@app.exception_handler(PrivacyViolation)
def _privacy(_: Request, e: PrivacyViolation) -> JSONResponse:
    """Có chỗ định đưa dữ liệu chưa kiểm chứng vào prompt.

    Không bao giờ nên xảy ra. Nếu xảy ra thì là lỗi nghiêm trọng, ghi log mức
    error chứ không nuốt đi.
    """
    log.error("PrivacyViolation: %s", e)
    return _err("PRIVACY_VIOLATION", str(e)[:300], 500)


@app.exception_handler(QueryError)
def _query(_: Request, e: QueryError) -> JSONResponse:
    return _err("QUERY_ERROR", str(e)[:300], 400)


def _dem_endpoint() -> int:
    """Số điểm cuối đang phục vụ."""
    try:
        return sum(1 for p, ops in app.openapi()["paths"].items()
                   if p.startswith("/api/")
                   for m in ops if m in ("get", "post", "put", "patch", "delete"))
    except Exception:  # noqa: BLE001
        return -1


@app.get("/health")
def health() -> dict:
    """Kiểm tra sống — kèm SỐ ĐIỂM CUỐI đang phục vụ.

    Con số đó là để phát hiện một lỗi vận hành đã vấp và rất khó nhìn ra:
    trên Windows, `uvicorn --reload` đẻ tiến trình con bằng multiprocessing.
    Ctrl+C hoặc `taskkill /IM uvicorn.exe` giết tiến trình CHA nhưng CON sống
    sót và **vẫn giữ socket cổng 8000**. Lần chạy sau, server mới bind được
    (Windows cho phép) nhưng mọi yêu cầu vẫn tới tiến trình cũ — nên giao
    diện nhận 404 ở những điểm cuối vừa được thêm, còn log của server mới thì
    sạch bong vì nó không nhận được gì.

    So `endpoints` với số bạn mong đợi là biết ngay có đang nói chuyện với
    tiến trình cũ hay không. Cách dọn:

        Get-NetTCPConnection -LocalPort 8000 -State Listen |
            ForEach-Object { Stop-Process -Id $_.OwningProcess -Force }
    """
    return {"status": "ok", "version": app.version,
            "env": settings.app_env,
            "endpoints": _dem_endpoint(),
            "started_at": _KHOI_DONG}


@app.on_event("startup")
def _startup_tasks() -> None:
    """Đồng bộ ClickHouse nếu còn schema IPv4 cũ và làm nóng kết nối LLM ở nền."""
    import threading

    try:
        from app.data import auto_migrate, migrate
        ch = migrate.ClickHouse(settings.clickhouse_host, settings.clickhouse_port,
                                settings.clickhouse_admin_user,
                                settings.clickhouse_admin_password)
        if auto_migrate.needs_b12(ch):
            log.info("startup: phát hiện ClickHouse còn kiểu IPv4 -> tự nâng cấp B12")
            auto_migrate.main()
    except Exception as exc:  # noqa: BLE001
        log.warning("startup.auto_migrate skipped: %s", exc)

    from app.api.deps import warm_up
    threading.Thread(target=warm_up, name="llm-warmup", daemon=True).start()


@app.get("/api/health/detail")
def health_detail() -> dict:
    """Trạng thái từng thành phần — dùng khi gỡ lỗi triển khai."""
    out: dict = {"clickhouse": {}, "postgres": {}, "llm": {}, "mitre": {}}

    try:
        from app.query.executor import run_aggregate
        r = run_aggregate("SELECT count() FROM soc.soc_unified_events",
                          "acme", verified=True)
        out["clickhouse"] = {"ok": True, "events": r.rows[0][0] if r.rows else 0}
    except Exception as e:  # noqa: BLE001
        out["clickhouse"] = {"ok": False, "error": str(e)[:150]}

    try:
        from app.db.engine import fetch_one
        n = fetch_one("SELECT count(*) AS n FROM runs")
        out["postgres"] = {"ok": True, "runs": n["n"] if n else 0}
    except Exception as e:  # noqa: BLE001
        out["postgres"] = {"ok": False, "error": str(e)[:150]}

    try:
        from app.llm.registry import build_provider, provider_info
        out["llm"] = {"ok": True, **provider_info(build_provider())}
    except Exception as e:  # noqa: BLE001
        out["llm"] = {"ok": False, "error": str(e)[:150]}

    try:
        from app.rag import knowledge
        out["mitre"] = {"ok": knowledge.available(),
                        "techniques": len(knowledge.techniques())}
    except Exception as e:  # noqa: BLE001
        out["mitre"] = {"ok": False, "error": str(e)[:150]}

    out["status"] = "ok" if all(v.get("ok") for v in out.values()
                                if isinstance(v, dict)) else "degraded"
    return out

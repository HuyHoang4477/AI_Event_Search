"""Cấu hình tập trung cho toàn bộ backend.

Đọc từ biến môi trường (hoặc file .env). Không hardcode gì ở đây — đặc biệt là
tên model và mật khẩu, vì đó là hai thứ hay đổi nhất.

Ba nhóm quan trọng:
  - ClickHouse: dùng TÀI KHOẢN CỦA KHÁCH HÀNG, không phải soc_admin (mục 2G)
  - Guardrail : các ngưỡng mà bộ kiểm duyệt cưỡng chế (mục 5)
  - LLM       : nhà cung cấp nào, model nào (mục 6)
"""

from __future__ import annotations

from functools import lru_cache

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


# Nhà cung cấp chạy NGAY TRÊN MÁY — không cần khoá, và dữ liệu không rời khỏi
# hệ thống. Phân biệt này không phải chi tiết vặt: nếu báo cáo nói "mô hình
# chạy local, dữ liệu không đi đâu" thì chỉ đúng với danh sách này.
# `ollama_cloud` KHÔNG nằm trong đây — nó chạy trên máy chủ của Ollama.
LOCAL_PROVIDERS = frozenset({"ollama", "vllm", "fake"})

# Giá trị mẫu chép từ .env.example nhưng chưa thay bằng khoá thật.
_CHO_TRONG = {"changeme", "todo", "none", "null", "xxx", "your-api-key",
              "your_api_key", "your-key-here", "khoa-cua-ban"}


def la_kho_trong(v: str | None) -> bool:
    """Chuỗi này là CHỖ TRỐNG CHƯA ĐIỀN chứ không phải khoá thật?

    ĐÃ VẤP: `.env` chép từ `.env.example` nên mang theo nguyên các giá trị mẫu
    `sk-...`, `...`, `gsk_...`. Hệ thống đếm chúng là "đã có khoá" và báo mọi
    nhà cung cấp đều dùng được — rồi hỏng lúc gọi thật, với một thông báo lỗi
    của bên thứ ba chẳng liên quan gì tới nguyên nhân.

    **Báo `available: true` rồi hỏng lúc gọi còn tệ hơn báo thẳng là chưa có
    khoá.** Cái sau là một câu hành động được; cái trước là một cái bẫy.

    Ngưỡng 12 ký tự là an toàn: khoá ngắn nhất trong các nhà cung cấp đang hỗ
    trợ là DeepSeek `sk-` + 32 ký tự = 35. Không hãng nào cấp khoá 11 ký tự.
    """
    s = (v or "").strip()
    if not s:
        return True
    if "..." in s or s.startswith("<") or s.endswith(">"):
        return True
    if s.lower() in _CHO_TRONG:
        return True
    return len(s) < 12


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore"
    )

    app_env: str = "development"
    platform_admin_email: str = ""
    auth_required: bool = True
    auth_dev_user_id: int = Field(default=1, ge=0)
    auth_dev_tenant_id: str = "acme"
    auth_dev_email: str = "dev@localhost"
    auth_dev_role: str = "admin"
    google_client_id: str = ""
    google_client_secret: str = ""
    google_redirect_uri: str = "http://127.0.0.1:8000/api/auth/google/callback"
    auth_frontend_url: str = "http://127.0.0.1:3000"
    auth_cookie_secure: bool = True
    auth_encryption_key: str = ""
    auth_session_hours: int = Field(default=8, ge=1, le=24)

    @property
    def auth_frontend_origins(self) -> list[str]:
        """Nguồn giao diện được phép (CORS + CSRF).

        Với máy cục bộ, trình duyệt coi `localhost` và `127.0.0.1` là hai nguồn
        khác nhau nên nhận cả hai. Địa chỉ khác thì chỉ đúng nguồn đã khai.
        """
        url = self.auth_frontend_url.rstrip("/")
        for a, b in (("//localhost", "//127.0.0.1"), ("//127.0.0.1", "//localhost")):
            scheme, sep, rest = url.partition(a)
            if sep and (not rest or rest.startswith(":")):
                return [url, scheme + b + rest]
        return [url]

    @model_validator(mode="after")
    def validate_auth_mode(self) -> "Settings":
        if not self.auth_required and self.app_env not in {"development", "test"}:
            raise ValueError("AUTH_REQUIRED=false chỉ được phép ở development hoặc test")
        return self

    # ── PostgreSQL: kho vận hành ────────────────────────────────────
    #
    # `127.0.0.1` chứ KHÔNG phải `localhost`. Lý do đã vấp phải, đo được:
    # trên Windows `localhost` phân giải ra `::1` (IPv6) TRƯỚC, mà podman chỉ
    # công bố cổng trên IPv4. Máy khách chờ hết `connect_timeout` rồi mới lùi
    # về IPv4 — mỗi lần mở kết nối tốn ĐÚNG 10 giây:
    #
    #     127.0.0.1   OK        44 ms
    #     localhost   OK     10070 ms
    #
    # Một lời gọi API mở khoảng 8 kết nối, nên `POST /api/chat` mất 52 giây mà
    # không có lỗi nào — chỉ chậm. Đây cũng là nguyên nhân THẬT của
    # `psycopg_pool.PoolTimeout: pool initialization incomplete after 10 sec`:
    # pool không hề treo, nó chỉ hết giờ vì mỗi kết nối tốn đúng 10 giây.
    postgres_host: str = "127.0.0.1"
    postgres_port: int = 5432
    postgres_db: str = "soc_meta"
    postgres_user: str = "soc_app"
    postgres_password: str = "soc_app_pass"

    # ── ClickHouse: kho log ─────────────────────────────────────────
    # Cùng lý do IPv6 như `postgres_host` ở trên.
    clickhouse_host: str = "127.0.0.1"
    clickhouse_port: int = 8123
    clickhouse_database: str = "soc"

    # Tài khoản quản trị: CHỈ dùng cho nạp dữ liệu và migration.
    # Tuyệt đối không dùng cho đường phục vụ API.
    clickhouse_admin_user: str = "soc_admin"
    clickhouse_admin_password: str = "soc_pass"

    # ── Nạp từ CSDL có sẵn của khách hàng (app/data/db_guard.py) ──────
    # Dải mạng RIÊNG (10.x, 172.16.x, 192.168.x, fd00::/8) được phép nối tới,
    # cách nhau bằng dấu phẩy, vd "10.20.0.0/16,192.168.50.10/32". Rỗng = chặn
    # mọi địa chỉ riêng. Dù có trong danh sách, máy chủ NỘI BỘ của chính hệ
    # thống (ClickHouse, PostgreSQL...) vẫn luôn bị chặn.
    ingest_db_allowed_networks: str = ""
    ingest_db_timeout_s: int = Field(default=30, ge=5, le=600)

    # Mẫu tên tài khoản theo khách hàng. Row policy của ClickHouse gắn vào TÀI
    # KHOẢN, nên mỗi khách hàng phải có tài khoản riêng — dùng chung một tài
    # khoản thì policy không phân biệt được ai với ai (mục 2G.4).
    clickhouse_ai_user_pattern: str = "soc_ai_{tenant}"
    clickhouse_ai_password_pattern: str = "soc_ai_{tenant}_ro"
    clickhouse_explorer_user_pattern: str = "soc_explorer_{tenant}"
    clickhouse_explorer_password_pattern: str = "soc_exp_{tenant}_ro"

    ch_max_execution_time: int = 30
    ch_max_result_rows: int = 5000
    ch_max_rows_to_read: int = 50_000_000

    # ── ML: 3 bộ phát hiện MITRE từ notebooks/split (T1046, T1110, T1078) ──
    ml_shadow_enabled: bool = False
    ml_registry_dir: str = "models/registry"
    ml_shadow_max_windows_per_run: int = Field(default=4000, ge=1, le=10000)
    ml_mode_t1046: str = "shadow"
    ml_mode_t1110: str = "shadow"
    ml_mode_t1078: str = "shadow"
    ml_t1046_variant: str = "XGBoost"
    ml_baseline_lookback_days: int = Field(default=7, ge=0, le=30)
    ml_timezone: str = "UTC"

    # ── Bộ kiểm duyệt (mục 5) ───────────────────────────────────────
    allowed_tables: tuple[str, ...] = (
        "soc.soc_unified_events",
        "soc.v_scan_1m",
        "soc.v_auth_1m",
        "soc.v_session_1m",
    )
    max_limit: int = 1000
    # Gom nhóm theo cột định danh thì bắt buộc HAVING count() >= ngưỡng này.
    # Luật này để MÔ HÌNH không dựng lại được từng cá thể; chuyên viên SOC xem
    # dòng thô qua đường riêng (/api/events/search) thì không bị áp (mục 8C.3).
    k_anonymity_min: int = 5
    require_time_bound: bool = True
    enable_raw_sql_escape_hatch: bool = False

    # ── "Bây giờ" là bao giờ (mục 4.4) ──────────────────────────────
    # Dữ liệu là log lịch sử (AIT 2022, attack_data 2023), nên mọi câu hỏi
    # "24 giờ qua" tính theo giờ máy tính sẽ trả về RỖNG. Ở chế độ data_max,
    # "bây giờ" là sự kiện mới nhất trong bảng.
    time_anchor_mode: str = "data_max"

    # ── Chat đa lượt (mục 8B) ───────────────────────────────────────
    # Trần cứng để ngữ cảnh không tích tụ dần thành đường rò rỉ chậm.
    # Hạn mức gọi AI (app/ratelimit.py). Mỗi lần hỏi và mỗi lần duyệt đều gọi
    # mô hình trả phí; không có trần thì một tài khoản spam là đốt tiền API.
    llm_rate_user_per_minute: int = Field(default=10, ge=1)
    llm_rate_user_per_day: int = Field(default=300, ge=1)
    llm_rate_tenant_per_day: int = Field(default=3000, ge=1)

    chat_max_turns_in_context: int = 3
    chat_max_rows_per_turn: int = 2
    chat_max_entities_per_type: int = 8
    chat_max_context_bytes: int = 3000

    # ── Vòng lặp công cụ (mục 7) ────────────────────────────────────
    data_agent_max_tool_calls: int = 2
    security_agent_max_tool_calls: int = 2

    # ── LLM (mục 6) ─────────────────────────────────────────────────
    llm_provider: str = "openai_compat"
    llm_model: str = ""
    llm_base_url: str | None = None
    llm_api_key: str | None = None
    llm_temperature: float = 0.0
    llm_max_attempts: int = 3
    security_llm_model: str | None = None

    # ── Khoá riêng cho từng nhà cung cấp ────────────────────────────
    # Người dùng chọn mô hình trên giao diện, hệ thống tự lấy khoá tương ứng
    # từ đây. Khoá KHÔNG BAO GIỜ rời khỏi máy chủ: API chỉ trả về `có khoá`
    # hay `chưa có khoá`, không bao giờ trả về giá trị.
    #
    # `llm_api_key` ở trên vẫn dùng được, làm khoá dự phòng cho nhà cung cấp
    # đang đặt trong `llm_provider` — để cấu hình cũ chạy tiếp không phải sửa.
    openai_api_key: str | None = None
    deepseek_api_key: str | None = None
    gemini_api_key: str | None = None
    groq_api_key: str | None = None
    anthropic_api_key: str | None = None
    ollama_cloud_api_key: str | None = None
    viettelai_api_key: str | None = None

    def key_for(self, kind: str) -> str | None:
        """Khoá của một nhà cung cấp, theo thứ tự ưu tiên rõ ràng.

        1. Khoá riêng của nhà cung cấp đó (`DEEPSEEK_API_KEY`…)
        2. `LLM_API_KEY` — nhưng CHỈ khi nhà cung cấp đó đang là mặc định

        Điều kiện ở bước 2 quan trọng: nếu không có nó thì chọn Gemini trong
        khi `.env` chỉ có khoá DeepSeek sẽ gửi khoá DeepSeek sang Google. Vừa
        chắc chắn hỏng, vừa là rò rỉ khoá sang bên thứ ba.
        """
        kind = (kind or "").strip().lower()
        if kind in LOCAL_PROVIDERS:
            return None                      # chạy trên máy, không cần khoá
        # Giá trị mẫu chép từ `.env.example` được coi như CHƯA ĐIỀN. Không có
        # bước này thì một `.env` vừa sao chép sẽ báo mọi nhà cung cấp đều
        # dùng được, rồi hỏng lúc gọi thật.
        rieng = getattr(self, f"{kind}_api_key", None)
        if not la_kho_trong(rieng):
            return rieng
        if kind == (self.llm_provider or "").strip().lower() \
                and not la_kho_trong(self.llm_api_key):
            return self.llm_api_key
        return None

    # ── RAG ─────────────────────────────────────────────────────────
    chroma_path: str = "./vector_db"
    # Embedding phải chạy LOCAL: gọi API embedding là gửi chính văn bản đang
    # xử lý cho bên thứ ba, chọc thủng cam kết không lộ dữ liệu đúng tại lớp
    # đang tuyên bố bảo vệ (mục 9.2).
    embedding_model: str = "BAAI/bge-small-en-v1.5"

    @field_validator("time_anchor_mode")
    @classmethod
    def _check_anchor(cls, v: str) -> str:
        if v not in {"data_max", "wall_clock"}:
            raise ValueError("time_anchor_mode phải là 'data_max' hoặc 'wall_clock'")
        return v

    @field_validator("k_anonymity_min")
    @classmethod
    def _check_k(cls, v: int) -> int:
        if v < 2:
            raise ValueError("k_anonymity_min phải >= 2, nếu không thì vô nghĩa")
        return v

    @field_validator("ml_mode_t1046", "ml_mode_t1110", "ml_mode_t1078")
    @classmethod
    def _check_ml_mode(cls, v: str) -> str:
        val = (v or "shadow").strip().lower()
        if val not in {"off", "shadow", "advisory", "hybrid"}:
            raise ValueError("Chế độ ML phải là một trong: off, shadow, advisory, hybrid")
        return val

    @field_validator("ml_t1046_variant")
    @classmethod
    def _check_t1046_variant(cls, v: str) -> str:
        if v not in {"XGBoost", "RandomForest"}:
            raise ValueError("ML_T1046_VARIANT phải là 'XGBoost' hoặc 'RandomForest'")
        return v

    # ── Tiện ích ────────────────────────────────────────────────────
    @property
    def postgres_dsn(self) -> str:
        return (
            f"postgresql://{self.postgres_user}:{self.postgres_password}"
            f"@{self.postgres_host}:{self.postgres_port}/{self.postgres_db}"
        )

    @property
    def clickhouse_url(self) -> str:
        return f"http://{self.clickhouse_host}:{self.clickhouse_port}/"

    def clickhouse_ai_credentials(self, tenant: str) -> tuple[str, str]:
        """Tài khoản ClickHouse mà Data Agent dùng cho khách hàng này."""
        return (
            self.clickhouse_ai_user_pattern.format(tenant=tenant),
            self.clickhouse_ai_password_pattern.format(tenant=tenant),
        )

    def clickhouse_explorer_credentials(self, tenant: str) -> tuple[str, str]:
        """Tài khoản ClickHouse cho đường xem log thô của CON NGƯỜI."""
        return (
            self.clickhouse_explorer_user_pattern.format(tenant=tenant),
            self.clickhouse_explorer_password_pattern.format(tenant=tenant),
        )


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()

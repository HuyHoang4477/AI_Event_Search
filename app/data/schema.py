"""Nguồn sự thật duy nhất cho bộ cột chung (unified schema).

Mọi thứ khác đều SINH RA từ file này:

    - DDL ClickHouse          -> clickhouse_ddl()
    - Danh mục cột cho AI     -> llm_catalog()
    - Câu SELECT cho DuckDB   -> duckdb_select_list()
    - Bảng độ phủ cho báo cáo -> app/data/coverage.py

Lý do tồn tại: repo từng có ba bộ tên cột mâu thuẫn nhau (init.sql dùng gạch dưới,
filter_bronze_parquet_to_18cols.py dùng dấu chấm, services/ingestion/models.py dùng
bộ thứ ba). Khai báo một lần rồi sinh ra tất cả thì không thể lệch nhau được nữa.

Quy ước đặt tên: ECS phẳng, gạch dưới (`source_ip`, không phải `source.ip`).
Trong ClickHouse dấu chấm bị hiểu là "database.bảng" nên phải bọc backtick, mà AI
sinh SQL sẽ quên backtick gần như mọi lần. Ánh xạ sang ECS chuẩn:
`ecs_name.replace('.', '_')`, đảo ngược được.

Chạy trực tiếp để xem thống kê và sinh DDL:

    python -m app.data.schema --stats
    python -m app.data.schema --ddl --out database/clickhouse/01_schema.sql
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

TABLE = "soc_unified_events"
DATABASE = "soc"
SCHEMA_VERSION = "1.0.0"


class Role(str, Enum):
    """Vai trò của cột — quyết định AI được làm gì với nó.

    Đây là cơ chế cưỡng chế chính của bộ kiểm duyệt lớp 1.
    """

    TIME = "time"
    IDENTIFIER = "identifier"  # gom nhóm được, NHƯNG phải kèm HAVING count() >= k
    DIMENSION = "dimension"  # gom nhóm tự do
    MEASURE = "measure"  # tính toán số học
    TEXT = "text"  # CHỈ lọc — gom nhóm theo cột text là đường rò rỉ log thô
    META = "meta"  # cột quản trị, AI không thấy


# Phép tính cho phép theo từng vai trò.
_AGGS_BY_ROLE: dict[Role, tuple[str, ...]] = {
    Role.TIME: ("min", "max", "count"),
    Role.IDENTIFIER: ("count_distinct", "count"),
    Role.DIMENSION: ("count_distinct", "count"),
    Role.MEASURE: ("sum", "avg", "min", "max", "p95", "count", "count_distinct"),
    Role.TEXT: (),
    Role.META: (),
}

# Phép lọc cho phép theo họ kiểu dữ liệu.
_OPS_IP = ("eq", "neq", "in", "not_in", "cidr", "is_null", "is_not_null")
_OPS_NUM = ("eq", "neq", "gt", "gte", "lt", "lte", "in", "not_in", "between", "is_null")
_OPS_ENUM = ("eq", "neq", "in", "not_in", "is_empty", "is_not_empty")
_OPS_TEXT = ("contains", "starts_with", "eq", "neq", "is_empty", "is_not_empty")
_OPS_TIME = ("between", "gte", "lte")


@dataclass(frozen=True, slots=True)
class Column:
    name: str
    ch_type: str
    role: Role
    group: str
    description: str
    examples: tuple[str, ...] = ()
    enum_values: tuple[str, ...] = ()
    codec: str = ""
    # Ghi đè mặc định theo vai trò khi cần.
    allowed_aggs_override: tuple[str, ...] | None = None
    filter_ops_override: tuple[str, ...] | None = None

    @property
    def allowed_aggs(self) -> tuple[str, ...]:
        if self.allowed_aggs_override is not None:
            return self.allowed_aggs_override
        return _AGGS_BY_ROLE[self.role]

    @property
    def filter_ops(self) -> tuple[str, ...]:
        if self.filter_ops_override is not None:
            return self.filter_ops_override
        if self.role is Role.META:
            return ()
        if self.role is Role.TIME:
            return _OPS_TIME
        if self.role is Role.TEXT:
            return _OPS_TEXT
        if self.is_ip:
            return _OPS_IP
        if any(t in self.ch_type for t in ("Int", "Float")):
            return _OPS_NUM
        return _OPS_ENUM

    @property
    def is_ip(self) -> bool:
        return "IPv4" in self.ch_type or "IPv6" in self.ch_type

    @property
    def is_map(self) -> bool:
        return self.ch_type.startswith("Map(")

    @property
    def llm_visible(self) -> bool:
        """AI có thấy cột này trong danh mục không."""
        return self.role is not Role.META and not self.is_map

    @property
    def groupable(self) -> bool:
        """AI có đưa được cột này vào `dimensions` hoặc `metrics` không.

        Cột TEXT thấy được (để lọc) nhưng không gom nhóm được.
        """
        return self.llm_visible and self.role is not Role.TEXT

    @property
    def nullable(self) -> bool:
        return "Nullable(" in self.ch_type


def _c(*args, **kwargs) -> Column:
    return Column(*args, **kwargs)


# ══════════════════════════════════════════════════════════════════════════
# 65 CỘT, CHIA 10 NHÓM (v2 thêm source_address, destination_address;
# B12 thêm user_target_name, dns_question_name, tls_server_name, registry_path,
# cloud_account_id, cloud_region và đổi source_ip/destination_ip sang IPv6)
# ══════════════════════════════════════════════════════════════════════════

COLUMNS: tuple[Column, ...] = (
    # ── Nhóm 1 — Thời gian và định danh (10) ─────────────────────────────
    _c("timestamp", "DateTime64(3, 'UTC')", Role.TIME, "time",
       "Thời điểm sự kiện xảy ra (UTC).",
       codec="CODEC(DoubleDelta, ZSTD(1))"),
    _c("event_end", "Nullable(DateTime64(3, 'UTC'))", Role.TIME, "time",
       "Thời điểm kết thúc, với sự kiện có khoảng thời lượng (luồng mạng, phiên).",
       codec="CODEC(DoubleDelta, ZSTD(1))"),
    _c("event_id", "String", Role.IDENTIFIER, "time",
       "Mã duy nhất của sự kiện, băm từ NỘI DUNG (không băm collector_id — xem mục 2H.5).",
       codec="CODEC(ZSTD(1))"),
    _c("tenant_id", "LowCardinality(String)", Role.META, "time",
       "Khách hàng sở hữu dữ liệu. Bộ dịch SQL tự chèn từ phiên đăng nhập; AI không được lọc.",
       examples=("acme", "globex")),
    _c("source_system", "LowCardinality(String)", Role.DIMENSION, "time",
       "Loại log (khớp với id của quy tắc ánh xạ YAML).",
       examples=("sshd_auth", "winsec_logon", "apache_access", "sysmon", "zeek_conn")),
    _c("event_kind", "LowCardinality(String)", Role.DIMENSION, "time",
       "Đơn vị quan sát: sự kiện điểm, luồng mạng, hay cảnh báo.",
       enum_values=("event", "flow", "alert")),
    _c("event_category", "LowCardinality(String)", Role.DIMENSION, "time",
       "Nhóm nghiệp vụ của sự kiện (theo ECS event.category). iam = tạo/sửa tài "
       "khoản, quyền; session = mở/đóng phiên; configuration = đổi cấu hình; intrusion_detection = cảnh báo "
       "IDS/IPS; registry = khoá registry Windows.",
       enum_values=("authentication", "session", "network", "process", "web", "file",
                    "email", "iam", "configuration", "intrusion_detection", "registry")),
    _c("event_action", "LowCardinality(String)", Role.DIMENSION, "time",
       "Hành động cụ thể.",
       examples=("logon", "logoff", "process_start", "connection", "http_request")),
    _c("event_outcome", "LowCardinality(String)", Role.DIMENSION, "time",
       "Kết quả hành động. Chuỗi rỗng nghĩa là nguồn không có khái niệm này.",
       enum_values=("success", "failure", "unknown", "")),
    _c("event_code", "LowCardinality(String)", Role.DIMENSION, "time",
       "Mã sự kiện gốc của nguồn.",
       examples=("4624", "4625", "1", "3")),

    # ── Nhóm 2 — Nguồn quan sát (6) ──────────────────────────────────────
    _c("observer_vendor", "LowCardinality(String)", Role.DIMENSION, "observer",
       "Hãng của hệ thống sinh log.", examples=("Microsoft", "OpenSSH", "Apache")),
    _c("observer_product", "LowCardinality(String)", Role.DIMENSION, "observer",
       "Sản phẩm sinh log.", examples=("Sysmon", "sshd", "Apache", "Zeek")),
    _c("observer_type", "LowCardinality(String)", Role.DIMENSION, "observer",
       "Loại hệ thống quan sát.",
       enum_values=("endpoint", "network", "firewall", "ids", "webserver", "cloud")),
    _c("observer_host", "LowCardinality(String)", Role.IDENTIFIER, "observer",
       "Thiết bị GHI LẠI sự kiện — có thể khác host_name. Tường lửa ghi log về máy khác "
       "thì observer_host là tường lửa, host_name là máy bị tác động.",
       examples=("fw-edge-01", "syslog-relay-01")),
    _c("agent_id", "LowCardinality(String)", Role.DIMENSION, "observer",
       "Tiến trình gửi log về hệ thống.", examples=("filebeat-a3f9", "manual_upload")),
    _c("collector_id", "LowCardinality(String)", Role.META, "observer",
       "Trỏ tới bảng collectors trong PostgreSQL. Dùng truy ngược nguồn gốc dòng dữ liệu."),

    # ── Nhóm 3 — Mạng (13) ───────────────────────────────────────────────
    # B12: kiểu IPv6 — chứa được CẢ IPv4 (lưu dạng ::ffff:a.b.c.d) lẫn IPv6.
    # Trước đây là IPv4: IP v6 (Office 365, Entra, Sysmon, máy chủ dual-stack) ra
    # NULL ở đây và AI / dashboard / bảng gold không thấy. ĐỌC ra chữ thì luôn
    # qua `ip_sql()` để IPv4 hiện "10.0.0.5" chứ không phải "::ffff:10.0.0.5";
    # so sánh thì dùng toIPv6('10.0.0.5') (tự quy về dạng ::ffff:).
    _c("source_ip", "Nullable(IPv6)", Role.IDENTIFIER, "network",
       "Địa chỉ IP nguồn, IPv4 hoặc IPv6.", examples=("203.0.113.45", "10.0.0.42", "2001:db8::1"),
       codec="CODEC(ZSTD(1))"),
    _c("destination_ip", "Nullable(IPv6)", Role.IDENTIFIER, "network",
       "Địa chỉ IP đích, IPv4 hoặc IPv6.", codec="CODEC(ZSTD(1))"),
    # Dạng chữ của IP (ECS `source.address`). Từ B12 trùng thông tin với cột
    # IPv6 ở trên; giữ lại cho view ECS và dữ liệu nạp trước B12.
    _c("source_address", "String", Role.META, "network",
       "IP nguồn dạng chữ, gồm cả IPv6. IPv4-mapped (::ffff:a.b.c.d) đã quy về IPv4.",
       examples=("203.0.113.45", "2001:db8::1"), codec="CODEC(ZSTD(1))"),
    _c("destination_address", "String", Role.META, "network",
       "IP đích dạng chữ, gồm cả IPv6.", codec="CODEC(ZSTD(1))"),
    _c("source_port", "Nullable(UInt16)", Role.DIMENSION, "network",
       "Cổng nguồn.", codec="CODEC(T64, ZSTD(1))"),
    _c("destination_port", "Nullable(UInt16)", Role.DIMENSION, "network",
       "Cổng đích.", examples=("22", "80", "443", "3389"),
       codec="CODEC(T64, ZSTD(1))"),
    _c("network_transport", "LowCardinality(String)", Role.DIMENSION, "network",
       "Giao thức tầng vận chuyển.", enum_values=("tcp", "udp", "icmp", "")),
    _c("network_protocol", "LowCardinality(String)", Role.DIMENSION, "network",
       "Giao thức tầng ứng dụng.", examples=("ssh", "http", "dns", "smb")),
    _c("network_direction", "LowCardinality(String)", Role.DIMENSION, "network",
       "Hướng kết nối (theo ECS). Thiết bị mạng: inbound/outbound/internal/external. "
       "Log từ CHÍNH MÁY (Sysmon, Windows): ingress/egress — nhìn từ máy đó.",
       enum_values=("inbound", "outbound", "internal", "external", "ingress", "egress", "")),
    _c("network_connection_state", "LowCardinality(String)", Role.DIMENSION, "network",
       "Trạng thái kết nối (Zeek conn_state). S0 = gửi SYN không được hồi đáp — "
       "chữ ký rà quét cổng mạnh nhất.",
       examples=("S0", "REJ", "RSTO", "SF")),
    _c("network_duration", "Nullable(Float32)", Role.MEASURE, "network",
       "Thời lượng kết nối, đơn vị GIÂY (luôn luôn là giây, đã chuẩn hoá).",
       codec="CODEC(Gorilla, ZSTD(1))"),
    # B12 — trước đây chen vào url_domain cùng với tên miền HTTP, nên không tách
    # được "máy nào tra tên miền lạ" (DNS) khỏi "máy nào mở trang web".
    _c("dns_question_name", "String", Role.DIMENSION, "network",
       "Tên miền được TRA CỨU DNS (ECS dns.question.name). Tên miền dài, ngẫu nhiên "
       "hoặc rất nhiều tên con của một miền là dấu hiệu DGA / đường hầm DNS (T1071.004).",
       examples=("login.microsoftonline.com", "x7k2p9.evil-c2.top"), codec="CODEC(ZSTD(1))"),
    _c("tls_server_name", "String", Role.DIMENSION, "network",
       "Tên máy chủ trong bắt tay TLS — SNI (ECS tls.client.server_name). Thấy được "
       "đích của kết nối HTTPS mà không cần giải mã.",
       examples=("github.com", "api.telegram.org"), codec="CODEC(ZSTD(1))"),

    # ── Nhóm 4 — Lưu lượng (4) ───────────────────────────────────────────
    _c("source_bytes", "Nullable(UInt64)", Role.MEASURE, "traffic",
       "Số byte gửi từ nguồn.", codec="CODEC(T64, ZSTD(1))"),
    _c("destination_bytes", "Nullable(UInt64)", Role.MEASURE, "traffic",
       "Số byte trả về từ đích. Bằng 0 là dấu hiệu rà quét (gõ cửa không ai trả lời).",
       codec="CODEC(T64, ZSTD(1))"),
    _c("source_packets", "Nullable(UInt32)", Role.MEASURE, "traffic",
       "Số gói tin từ nguồn.", codec="CODEC(T64, ZSTD(1))"),
    _c("destination_packets", "Nullable(UInt32)", Role.MEASURE, "traffic",
       "Số gói tin từ đích.", codec="CODEC(T64, ZSTD(1))"),

    # ── Nhóm 5 — Danh tính và xác thực (7) — trục chính của T1110/T1078 ──
    _c("host_name", "LowCardinality(String)", Role.IDENTIFIER, "identity",
       "Máy mà sự kiện XẢY RA TRÊN (khác observer_host).",
       examples=("mail", "web-01", "PC-042")),
    _c("user_name", "LowCardinality(String)", Role.IDENTIFIER, "identity",
       "Tài khoản liên quan tới sự kiện. Cột quyết định cho T1110 và T1078.",
       examples=("administrator", "jhall", "svc_backup")),
    _c("user_domain", "LowCardinality(String)", Role.DIMENSION, "identity",
       "Miền của tài khoản.", examples=("CORP", "WORKGROUP")),
    # B12 — người LÀM (user_name) khác người BỊ tác động. 4732 "alice thêm bob
    # vào Domain Admins": thiếu cột này thì bob nằm ở extra_fields, AI không thấy.
    _c("user_target_name", "LowCardinality(String)", Role.IDENTIFIER, "identity",
       "Tài khoản BỊ tác động: được thêm vào nhóm, bị tạo / xoá / đổi mật khẩu "
       "(ECS user.target.name). user_name là người thực hiện.",
       examples=("bob", "svc_backup")),
    _c("logon_type", "LowCardinality(String)", Role.DIMENSION, "identity",
       "Kiểu đăng nhập. Windows: 2=tại chỗ, 3=qua mạng, 10=RDP. Linux: ssh.",
       examples=("2", "3", "10", "ssh")),
    _c("auth_failure_reason", "LowCardinality(String)", Role.DIMENSION, "identity",
       "Lý do xác thực thất bại. Sai mật khẩu trên MỘT tài khoản = dò mật khẩu thường; "
       "user không tồn tại trên NHIỀU tài khoản = rải mật khẩu (T1110.003).",
       enum_values=("bad_password", "unknown_user", "locked", "expired", "")),
    _c("auth_package", "LowCardinality(String)", Role.DIMENSION, "identity",
       "Cơ chế xác thực.", examples=("NTLM", "Kerberos", "password", "publickey")),

    # ── Nhóm 6 — Tiến trình và file (8) ──────────────────────────────────
    _c("process_name", "String", Role.DIMENSION, "process",
       "Tên tiến trình.", examples=("powershell.exe", "sshd", "cmd.exe"),
       codec="CODEC(ZSTD(1))"),
    _c("process_command_line", "String", Role.TEXT, "process",
       "Dòng lệnh đầy đủ. CHỈ lọc được, không gom nhóm được.",
       codec="CODEC(ZSTD(1))"),
    _c("process_pid", "Nullable(UInt32)", Role.IDENTIFIER, "process",
       "Mã tiến trình.", codec="CODEC(T64, ZSTD(1))"),
    _c("process_parent_name", "String", Role.DIMENSION, "process",
       "Tên tiến trình cha.", codec="CODEC(ZSTD(1))"),
    _c("process_parent_pid", "Nullable(UInt32)", Role.IDENTIFIER, "process",
       "Mã tiến trình cha.", codec="CODEC(T64, ZSTD(1))"),
    _c("file_path", "String", Role.TEXT, "process",
       "Đường dẫn file. CHỈ lọc được.", codec="CODEC(ZSTD(1))"),
    _c("file_hash_sha256", "String", Role.IDENTIFIER, "process",
       "Mã băm SHA-256 của file.", codec="CODEC(ZSTD(1))"),
    _c("registry_path", "String", Role.TEXT, "process",
       "Khoá registry Windows bị đọc / ghi (ECS registry.path). CHỈ lọc được. Khoá "
       "Run / RunOnce / Services là chỗ cài bám trụ (T1547.001).",
       examples=("HKLM\\SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\Run\\updater",),
       codec="CODEC(ZSTD(1))"),

    # ── Nhóm 7 — Web (6) ─────────────────────────────────────────────────
    _c("http_method", "LowCardinality(String)", Role.DIMENSION, "web",
       "Phương thức HTTP.", enum_values=("GET", "POST", "PUT", "DELETE", "HEAD", "")),
    _c("http_response_status_code", "Nullable(UInt16)", Role.DIMENSION, "web",
       "Mã trạng thái HTTP. Tỉ lệ 404 cao là chữ ký rà quét đường dẫn web.",
       examples=("200", "404", "403", "500"), codec="CODEC(T64, ZSTD(1))"),
    _c("url_path", "String", Role.TEXT, "web",
       "Đường dẫn URL. CHỈ lọc được. Đếm số đường dẫn khác nhau thì dùng bảng tổng hợp.",
       codec="CODEC(ZSTD(1))"),
    _c("url_domain", "String", Role.DIMENSION, "web",
       "Tên miền được truy cập.", codec="CODEC(ZSTD(1))"),
    _c("url_query", "String", Role.TEXT, "web",
       "Chuỗi tham số URL. CHỈ lọc được.", codec="CODEC(ZSTD(1))"),
    _c("user_agent", "String", Role.TEXT, "web",
       "Chuỗi User-Agent. CHỈ lọc được — công cụ quét thường để lộ tên ở đây "
       "(WPScan, dirb, nmap).", codec="CODEC(ZSTD(1))"),

    # ── Nhóm 8 — Phát hiện và làm giàu (3) ───────────────────────────────
    _c("rule_name", "LowCardinality(String)", Role.DIMENSION, "detection",
       "Tên luật phát hiện đã kích hoạt (nếu nguồn là hệ thống cảnh báo)."),
    _c("rule_severity", "LowCardinality(String)", Role.DIMENSION, "detection",
       "Mức nghiêm trọng do nguồn gán.",
       enum_values=("critical", "high", "medium", "low", "informational", "")),
    _c("enrich_geo_country_iso", "LowCardinality(String)", Role.DIMENSION, "detection",
       "Mã quốc gia của IP sau khi làm giàu.", examples=("VN", "US", "CN")),

    # ── Nhóm 9 — Đám mây (2) — B12 ───────────────────────────────────────
    _c("cloud_account_id", "LowCardinality(String)", Role.DIMENSION, "cloud",
       "Tài khoản / subscription / tenant đám mây nơi sự kiện xảy ra (ECS "
       "cloud.account.id). Hành động ở tài khoản lạ = dấu hiệu dùng khoá bị lộ.",
       examples=("123456789012",)),
    _c("cloud_region", "LowCardinality(String)", Role.DIMENSION, "cloud",
       "Vùng đám mây (ECS cloud.region). Tạo tài nguyên ở vùng chưa từng dùng là "
       "dấu hiệu đào tiền ảo bằng tài khoản bị chiếm.",
       examples=("us-east-1", "ap-southeast-1")),

    # ── Nhóm 10 — Mở rộng và xuất xứ (6) ──────────────────────────────────
    _c("message", "String", Role.TEXT, "provenance",
       "Dòng log gốc dạng chữ. CHỈ lọc được — gom nhóm theo cột này là bản dump log thô "
       "đội lốt GROUP BY.", codec="CODEC(ZSTD(3))"),
    _c("extra_fields", "Map(LowCardinality(String), String)", Role.META, "provenance",
       "Trường riêng của từng nguồn chưa được đề bạt thành cột. AI không thấy."),
    _c("flow_features", "Map(LowCardinality(String), Float64)", Role.META, "provenance",
       "Đặc trưng thống kê của luồng mạng (CIC-IDS2017, UNSW-NB15). AI không thấy."),
    _c("parser_version", "LowCardinality(String)", Role.META, "provenance",
       "Phiên bản bộ đọc đã sinh ra dòng này."),
    _c("mapping_rule_version", "UInt16", Role.META, "provenance",
       "Phiên bản quy tắc ánh xạ YAML đã dùng."),
    _c("ingested_at", "DateTime64(3, 'UTC')", Role.META, "provenance",
       "Thời điểm nạp vào hệ thống (khác timestamp là thời điểm sự kiện xảy ra).",
       codec="CODEC(DoubleDelta, ZSTD(1))"),
)


# ══════════════════════════════════════════════════════════════════════════
# TRA CỨU
# ══════════════════════════════════════════════════════════════════════════

BY_NAME: dict[str, Column] = {c.name: c for c in COLUMNS}

GROUPS: dict[str, str] = {
    "time": "Thời gian và định danh",
    "observer": "Nguồn quan sát",
    "network": "Mạng",
    "traffic": "Lưu lượng",
    "identity": "Danh tính và xác thực",
    "process": "Tiến trình và file",
    "web": "Web",
    "detection": "Phát hiện và làm giàu",
    "cloud": "Đám mây",
    "provenance": "Mở rộng và xuất xứ",
}

# Cột nào không có giá trị NULL mà dùng chuỗi rỗng làm "không biết".
# Nhờ vậy AI chỉ phải học một thành ngữ: WHERE col != ''
EMPTY_MEANS_UNKNOWN = tuple(
    c.name for c in COLUMNS if c.ch_type.startswith("LowCardinality(String)")
    or c.ch_type == "String"
)


def ip_sql(expr: str) -> str:
    """SQL đọc một cột IP (IPv6) ra chữ: IPv4 hiện "10.0.0.5", không phải
    "::ffff:10.0.0.5". Dùng ở MỌI chỗ đưa IP ra JSON, biểu đồ, isIPAddressInRange.
    """
    return f"replaceRegexpOne(toString({expr}), '^::ffff:', '')"


def column(name: str) -> Column:
    try:
        return BY_NAME[name]
    except KeyError:
        raise KeyError(f"Không có cột '{name}' trong bộ cột chung") from None


def by_role(role: Role) -> tuple[Column, ...]:
    return tuple(c for c in COLUMNS if c.role is role)


def llm_visible_columns() -> tuple[Column, ...]:
    return tuple(c for c in COLUMNS if c.llm_visible)


def groupable_columns() -> tuple[Column, ...]:
    return tuple(c for c in COLUMNS if c.groupable)


# ══════════════════════════════════════════════════════════════════════════
# SINH DDL CLICKHOUSE
# ══════════════════════════════════════════════════════════════════════════

# Chỉ mục phụ, chọn đúng cho 3 kịch bản MITRE trong phạm vi đề tài.
SKIP_INDEXES: tuple[tuple[str, str, str, int], ...] = (
    ("idx_user", "user_name", "bloom_filter", 4),
    ("idx_src_ip", "source_ip", "bloom_filter", 4),
    ("idx_observer_host", "observer_host", "bloom_filter", 4),
    ("idx_dst_port", "destination_port", "set(256)", 4),
    ("idx_msg", "message", "tokenbf_v1(8192, 3, 0)", 4),
)

PARTITION_BY = "(tenant_id, source_system, toYYYYMM(timestamp))"
# source_ip KHONG nam trong khoa sap xep: no la Nullable(IPv6) (0.0.0.0 la gia tri
# hop le nen khong dung lam mac dinh duoc), ma ClickHouse tu choi cot nullable trong
# sorting key tru khi bat allow_nullable_key - mot thiet lap nen tranh.
# Truy van theo source_ip dua vao chi muc bloom_filter idx_src_ip ben duoi.
ORDER_BY = "(event_category, timestamp, event_id)"


def _default_clause(c: Column) -> str:
    """Cột chữ dùng '' làm 'không biết'; IP và số đo thì để NULL thật.

    Lý do: '' bỏ được IS NULL khỏi gánh nặng của AI, nhưng 0.0.0.0 và 0 là giá trị
    hợp lệ nên không dùng làm giá trị mặc định được (đây chính là lỗi ở
    services/ingestion/sysmon_loader.py:37-47).
    """
    if c.nullable or c.is_map:
        return ""
    # event_id la khoa: rong nghia la hong, khong phai "chua biet".
    if c.name == "event_id":
        return ""
    if c.ch_type.startswith("LowCardinality(String)") or c.ch_type == "String":
        return " DEFAULT ''"
    if c.name == "ingested_at":
        return " DEFAULT now64(3)"
    if c.name == "mapping_rule_version":
        return " DEFAULT 1"
    return ""


def clickhouse_ddl() -> str:
    """Sinh CREATE TABLE cho bảng chính."""
    lines: list[str] = [
        f"-- SINH TỰ ĐỘNG từ src/app/data/schema.py (phiên bản {SCHEMA_VERSION}).",
        "-- Đừng sửa tay file này — sửa schema.py rồi chạy:",
        "--   python -m app.data.schema --ddl --out database/clickhouse/01_schema.sql",
        "",
        f"CREATE DATABASE IF NOT EXISTS {DATABASE};",
        "",
        f"CREATE TABLE IF NOT EXISTS {DATABASE}.{TABLE}",
        "(",
    ]

    body: list[str] = []
    current_group = ""
    for c in COLUMNS:
        if c.group != current_group:
            current_group = c.group
            n = sum(1 for x in COLUMNS if x.group == current_group)
            body.append(f"\n    -- {GROUPS[current_group]} ({n} cột)")
        body.append(f"    {c.name} {c.ch_type}{_default_clause(c)}{_suffix(c)}")

    for name, col, idx_type, gran in SKIP_INDEXES:
        body.append(f"    INDEX {name} {col} TYPE {idx_type} GRANULARITY {gran}")

    # Nối bằng dấu phẩy — KHÔNG để dấu phẩy thừa ở cuối.
    # (Lỗi #1 trong kế hoạch: init.sql cũ có dấu phẩy thừa trong ORDER BY nên
    #  CREATE TABLE không bao giờ chạy được.)
    rendered: list[str] = []
    real = [b for b in body if not b.lstrip().startswith("--") and b.strip()]
    for b in body:
        if b in real and b is not real[-1]:
            rendered.append(b + ",")
        else:
            rendered.append(b)

    lines.extend(rendered)
    lines.extend([
        ")",
        "ENGINE = MergeTree",
        f"PARTITION BY {PARTITION_BY}",
        f"ORDER BY {ORDER_BY}",
        "SETTINGS index_granularity = 8192;",
    ])
    return "\n".join(lines) + "\n"


def _suffix(c: Column) -> str:
    return f" {c.codec}" if c.codec else ""


# ══════════════════════════════════════════════════════════════════════════
# SINH DANH MỤC CHO AI
# ══════════════════════════════════════════════════════════════════════════

def llm_catalog() -> list[dict]:
    """Danh mục cột mà Data Agent đọc. Cột META và Map bị loại hẳn."""
    out = []
    for c in llm_visible_columns():
        entry: dict = {
            "name": c.name,
            "type": c.ch_type,
            "role": c.role.value,
            "group": c.group,
            "description": c.description,
            "allowed_aggs": list(c.allowed_aggs),
            "filter_ops": list(c.filter_ops),
        }
        if c.enum_values:
            entry["enum_values"] = list(c.enum_values)
        if c.examples:
            entry["examples"] = list(c.examples)
        out.append(entry)
    return out


def duckdb_select_list(available: set[str] | None = None) -> str:
    """Câu SELECT chuẩn hoá cho tầng Silver.

    Cột nào nguồn không có thì điền giá trị mặc định đúng kiểu — nhờ vậy mọi nguồn
    đổ ra cùng một hình dạng và hợp nhất được bằng UNION ALL.
    """
    parts: list[str] = []
    for c in COLUMNS:
        if available is not None and c.name not in available:
            parts.append(f"{_duckdb_null_literal(c)} AS {c.name}")
        else:
            parts.append(c.name)
    return ",\n    ".join(parts)


def _duckdb_null_literal(c: Column) -> str:
    if c.is_map:
        return "MAP {}"
    if c.nullable:
        return "NULL"
    if c.ch_type.startswith("LowCardinality(String)") or c.ch_type == "String":
        return "''"
    if c.ch_type == "UInt16":
        return "0"
    return "NULL"


# ══════════════════════════════════════════════════════════════════════════
# TỰ KIỂM TRA
# ══════════════════════════════════════════════════════════════════════════

def validate() -> None:
    """Các bất biến của bộ cột. Chạy trong test và mỗi lần import bằng CLI."""
    names = [c.name for c in COLUMNS]
    dupes = {n for n in names if names.count(n) > 1}
    assert not dupes, f"Tên cột bị trùng: {dupes}"

    for c in COLUMNS:
        assert c.group in GROUPS, f"{c.name}: nhóm '{c.group}' không hợp lệ"
        assert c.description, f"{c.name}: thiếu mô tả"
        if c.role is Role.TEXT:
            assert not c.allowed_aggs, (
                f"{c.name}: cột TEXT không được có phép tính tổng hợp — "
                "đó là đường rò rỉ log thô"
            )

    # Cột trong chỉ mục phụ phải tồn tại.
    for _, col, _, _ in SKIP_INDEXES:
        assert col in BY_NAME, f"Chỉ mục trỏ tới cột không tồn tại: {col}"

    # Cột trong khoá sắp xếp / phân vùng phải tồn tại.
    for col in ("tenant_id", "source_system", "timestamp", "event_category",
                "event_id"):
        assert col in BY_NAME, f"Khoá trỏ tới cột không tồn tại: {col}"

    # ClickHouse tu choi cot nullable trong sorting key (loi ILLEGAL_COLUMN).
    for col in ORDER_BY.strip("()").split(", "):
        assert not column(col).nullable, (
            f"{col} la Nullable nen khong duoc nam trong ORDER BY"
        )

    # AI tuyệt đối không được thấy bảng đáp án hay các cột quản trị.
    for forbidden in ("tenant_id", "collector_id", "extra_fields", "flow_features"):
        assert not column(forbidden).llm_visible, (
            f"{forbidden} không được lọt vào danh mục của AI"
        )


def stats() -> dict[str, int]:
    return {
        "tổng số cột": len(COLUMNS),
        "AI thấy trong danh mục": len(llm_visible_columns()),
        "gom nhóm / tính toán được": len(groupable_columns()),
        "chỉ lọc được (TEXT)": len(by_role(Role.TEXT)),
        "cột quản trị (META)": len(by_role(Role.META)),
        "định danh (IDENTIFIER)": len(by_role(Role.IDENTIFIER)),
        "số đo (MEASURE)": len(by_role(Role.MEASURE)),
    }


if __name__ == "__main__":
    import argparse
    import json
    import sys

    validate()
    ap = argparse.ArgumentParser(description="Bộ cột chung cho log an ninh")
    ap.add_argument("--ddl", action="store_true", help="sinh DDL ClickHouse")
    ap.add_argument("--catalog", action="store_true", help="sinh danh mục cột cho AI (JSON)")
    ap.add_argument("--stats", action="store_true", help="in thống kê")
    ap.add_argument(
        "--out",
        help="ghi ra file (UTF-8). Bỏ qua thì in ra stdout — trên Windows stdout "
             "mặc định là cp1252 nên sẽ hỏng với tiếng Việt, hãy dùng --out.",
    )
    args = ap.parse_args()

    if args.ddl:
        payload = clickhouse_ddl()
    elif args.catalog:
        payload = json.dumps(llm_catalog(), ensure_ascii=False, indent=2) + "\n"
    else:
        lines = [f"{k:32} {v:3}" for k, v in stats().items()]
        lines.append("")
        for g, label in GROUPS.items():
            n = sum(1 for c in COLUMNS if c.group == g)
            lines.append(f"  {label:28} {n:2} cột")
        payload = "\n".join(lines) + "\n"

    if args.out:
        with open(args.out, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(payload)
        print(f"Đã ghi {args.out} ({len(payload):,} ký tự)", file=sys.stderr)
    else:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stdout.write(payload)

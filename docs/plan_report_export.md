# Kế hoạch Triển khai: Tính năng Xuất Báo cáo (Report Export)

> **Cơ sở đặc tả:** [docs/spec_v2.md](file:///D:/AI%20Event%20Search/AI_Event_Search/docs/spec_v2.md) (Mục 5)  
> **Nhánh nền dự kiến:** `staging` (hoặc tạo nhánh mới `feat/report-export` tách từ `origin/staging`)

---

## 1. Mục tiêu & Nguyên tắc Thiết kế

Triển khai tính năng xuất báo cáo điều tra và tổng hợp SOC với 4 nguyên tắc cốt lõi:
1. **Tất định từ dữ liệu đã lưu & kiểm chứng:** Không gọi lại LLM khi xuất báo cáo; dựng trực tiếp từ snapshot đã lưu trong bảng `runs` (`prompt`, `sql_generated`, `edited_sql`, `approved_by`, `result_json`, `chart_json`, `assessment_json`, `evidence_verification`, `answer_json`, `token_usage`) và `/api/dashboard/overview`.
2. **Cách ly đa khách hàng & kiểm toán đầy đủ:** Mọi báo cáo gắn chặt `tenant_id`, mọi thao tác tạo/tải báo cáo hoặc xuất CSV đều ghi nhận vào `audit_log` (`action = 'report_export'`).
3. **An toàn dữ liệu:** Mặc định Investigation Report **không** nhúng log thô nhạy cảm; mọi file CSV đều chống **CSV Formula Injection** (escape tiền tố `=`, `+`, `-`, `@`, `\t`, `\r`).
4. **Tách bạch ML Shadow:** Nếu báo cáo tổng quan có số liệu từ `soc_ml_shadow_scores`, luôn gắn nhãn rõ là **Shadow / Observational (không tạo cảnh báo)**.

---

## 2. Kiến trúc & Các Thành phần Cần Thay đổi

### 2.1 Cơ sở dữ liệu PostgreSQL
#### [NEW] `database/postgres/014_reports.sql`
Tạo bảng lưu snapshot báo cáo bất biến để tra cứu lại và kiểm chứng toàn vẹn:
```sql
CREATE TABLE IF NOT EXISTS soc_reports (
    id                UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id         TEXT NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    created_by        BIGINT REFERENCES users(id),
    report_type       TEXT NOT NULL CHECK (report_type IN ('investigation', 'dashboard_summary')),
    source_run_id     UUID REFERENCES runs(id) ON DELETE SET NULL,
    source_session_id UUID REFERENCES sessions(id) ON DELETE SET NULL,
    title             TEXT NOT NULL,
    filters_json      JSONB NOT NULL DEFAULT '{}'::jsonb,
    payload_json      JSONB NOT NULL,
    content_sha256    TEXT NOT NULL,
    created_at        TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS soc_reports_tenant_time
    ON soc_reports (tenant_id, created_at DESC);
```

---

### 2.2 Backend — Module Báo cáo (`app/reports/`)

#### [NEW] `app/reports/__init__.py`
Khởi tạo package báo cáo.

#### [NEW] `app/reports/builder.py`
* `build_investigation_payload(tenant_id, *, run_id=None, session_id=None, include_rows_limit=200) -> dict`:
  * Truy vấn `runs` (và `sessions`) theo đúng `tenant_id`; từ chối nếu run chưa ở trạng thái `done` hoặc thuộc tenant khác.
  * Dựng cấu trúc chuẩn 7 phần theo `spec_v2.md`:
    1. `metadata` (`report_id`, `tenant_id`, `created_by`, `created_at_utc`, `session_id`, `run_id`, `llm_provider`, `llm_model`, `token_usage`)
    2. `executive_summary` (`prompt`, `answer`, `severity`, `evidence_verified`)
    3. `query_transparency` (`sql_executed` = `edited_sql or sql_generated`, `approved_by`, `approved_at`, `guardrail_verdict`, `row_count`)
    4. `results` (`columns`, `rows` giới hạn `include_rows_limit`, `chart_spec`)
    5. `security_findings` (MITRE ATT&CK findings từ `assessment_json`)
    6. `recommendations` (khuyến nghị xử lý từ `assessment_json`)
    7. `integrity` (`content_sha256` tính trên canonical JSON trước khi đóng gói)
* `build_dashboard_summary_payload(tenant_id, user, *, hours=24, source="", hide_system=True) -> dict`:
  * Gọi trực tiếp hàm tổng hợp của `routes_dashboard.overview(...)` và đóng gói snapshot kèm chú thích tách biệt cho khối `ml_shadow`.

#### [NEW] `app/reports/renderers.py`
* `render_markdown(payload) -> str`: Xuất Markdown sạch, hỗ trợ bảng số liệu, khối SQL và danh sách MITRE findings.
* `render_json(payload) -> bytes`: Xuất JSON chuẩn UTF-8 (`indent=2`, `ensure_ascii=False`).
* `render_pdf(payload) -> bytes`: Sinh file `.pdf` nhị phân trực tiếp ở backend bằng **`reportlab`** (thêm vào `pyproject.toml`, thuần Python — chạy mượt trên cả Windows lẫn `Dockerfile` `python:3.12-slim` mà không cần cài thêm gói C/GTK như Pango/Cairo), kèm font TrueType hỗ trợ đầy đủ dấu tiếng Việt (`DejaVuSans` / `DejaVuSans-Bold` đóng gói hoặc dò tự động) với bố cục chuyên nghiệp: trang bìa/header, bảng metadata, khối SQL nền xám, bảng kết quả tự ngắt trang, thẻ MITRE findings, footer đánh số trang & SHA-256.
* `render_safe_csv(columns, rows) -> str`: Xuất CSV kèm UTF-8 BOM (mở đúng tiếng Việt trong Excel) và escape mọi ô bắt đầu bằng `=`, `+`, `-`, `@`, `\t`, `\r` (chống Formula Injection).

#### [NEW] `app/reports/store.py`
* `create_report(...)`, `list_reports(tenant_id, limit, offset)`, `get_report(tenant_id, report_id)`.
* `record_export_audit(tenant_id, user_id, *, run_id, action, detail, row_count, client_ip)` ghi vào bảng `audit_log`.

---

### 2.3 Backend — API Endpoints

#### [NEW] `app/api/routes_reports.py`
* `POST /api/reports/investigation` — Body: `{ run_id?, session_id?, title?, include_rows_limit? }` → Tạo snapshot vào `soc_reports`, ghi `audit_log`, trả metadata + `report_id`.
* `POST /api/reports/summary` — Body: `{ hours, source, hide_system, title? }` → Tạo snapshot tổng quan Dashboard.
* `GET /api/reports` — Liệt kê lịch sử báo cáo của tenant hiện tại.
* `GET /api/reports/{report_id}` — Trả metadata + `payload_json` để xem trước.
* `GET /api/reports/{report_id}/download?format=pdf|md|json` — Trả file nhị phân/text tải thẳng về máy (`Content-Disposition: attachment`, `application/pdf` cho PDF, header `X-Report-SHA256`), ghi `audit_log`.
* `POST /api/reports/events-csv` *(hoặc bổ sung vào `routes_events.py`)* — Xuất CSV tối đa 10.000 dòng từ kết quả tìm kiếm sự kiện (chỉ dùng `soc_explorer_<tenant>`, áp dụng `render_safe_csv`, ghi `audit_log`).

#### [MODIFY] [app/main.py](file:///D:/AI%20Event%20Search/AI_Event_Search/app/main.py)
* Đăng ký `routes_reports.router`.

---

### 2.4 Frontend — Giao diện Xuất & Quản lý Báo cáo

#### [NEW] `frontend/src/lib/api/reports.js`
* Các hàm gọi API `createInvestigationReport`, `createSummaryReport`, `listReports`, `getReport`, `downloadReport(reportId, format)`, `exportEventsCsv`.

#### [MODIFY] `frontend/src/lib/csv.js`
* Bổ sung chuẩn hóa chống CSV Formula Injection và UTF-8 BOM cho các chỗ xuất CSV phía client.

#### [MODIFY] `frontend/src/components/search/turn-bubble.jsx` & `frontend/src/app/search/page.jsx`
* Thêm nút **"Xuất báo cáo"** (dropdown chọn `Markdown`, `JSON`, `In / PDF`) trên từng lượt điều tra đã hoàn thành (`status === "done"`) và nút xuất cả phiên chat trên thanh tiêu đề `/search`.

#### [MODIFY] `frontend/src/app/dashboard/page.jsx`
* Thêm nút **"Xuất báo cáo tổng quan"** cạnh bộ lọc thời gian/nguồn.

#### [MODIFY] `frontend/src/app/audit/page.jsx`
* Thêm nút **"Xuất CSV"** cho bảng nhật ký kiểm toán.

#### [NEW] `frontend/src/app/reports/page.jsx` & [MODIFY] `frontend/src/components/app-shell.jsx`
* Thêm trang **Báo cáo (`/reports`)** hiển thị danh sách báo cáo đã xuất của tenant, xem nhanh metadata + SHA-256 và tải lại bất kỳ định dạng nào.

---

## 3. Kế hoạch Kiểm thử & Xác minh (Verification Plan)

### 3.1 Unit Tests (`tests/test_reports_unit.py`)
* Dựng payload từ `RunState` mẫu: đủ 7 phần, ưu tiên `edited_sql` khi analyst có chỉnh sửa tay, giữ đúng `evidence_verification`.
* Kiểm tra `content_sha256` tất định (2 lần dựng cùng dữ liệu cho cùng hash).
* Kiểm tra `render_safe_csv`: các chuỗi `=CMD|...`, `+1+1`, `-2`, `@SUM(...)` bị vô hiệu hóa đúng chuẩn.
* Kiểm tra từ chối xuất khi `run.status != 'done'`.
* Kiểm tra nhãn `ML Shadow` luôn ghi rõ `affects_alerts: false` trong bản Markdown/HTML.

### 3.2 Integration Tests (`tests/test_reports_api.py`)
* Tạo Investigation Report qua `POST /api/reports/investigation` và tải thành công `.md`, `.json`, `.html` (và `.pdf` nếu bật).
* **Tenant Isolation:** User thuộc `globex` gọi `GET /api/reports/{acme_report_id}` và `/download` phải nhận `404`.
* **Audit Trail:** Xác minh sau khi tạo/tải báo cáo có bản ghi `action = 'report_export'` tương ứng trong `audit_log`.

### 3.3 Kiểm tra Thủ công (Manual Verification)
* Chạy `uv run pytest tests/test_reports_unit.py` và chạy `npm run build` trong `frontend/` để xác nhận không lỗi biên dịch.
* Mở `/search` → chạy 1 truy vấn điều tra hoàn chỉnh → bấm **Xuất báo cáo** → kiểm tra hiển thị tiếng Việt, bảng số liệu, câu SQL đã duyệt và tải lại từ trang `/reports`.

---

## 4. Phương án kỹ thuật đã chốt

* **Xuất PDF trực tiếp:** Dùng **`reportlab`** ở backend trả thẳng file `.pdf` (`Content-Disposition: attachment`) để người dùng bấm tải về máy ngay — chạy ổn định trên cả Windows dev lẫn `Dockerfile` (`python:3.12-slim`) mà không phải cài thư viện hệ thống Pango/Cairo, hỗ trợ đầy đủ font Unicode tiếng Việt.
* **Nhánh triển khai:** Tách nhánh mới `feat/report-export` từ `origin/staging` (giữ nguyên các file docs untracked hiện có trên máy).

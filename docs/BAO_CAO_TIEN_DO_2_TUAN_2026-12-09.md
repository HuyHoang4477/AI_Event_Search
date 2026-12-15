# Báo Cáo Tiến Độ Thực Hiện Dự Án AI Event Search (2 Tuần Gần Nhất)

- **Khoảng thời gian:** 25/11/2026 – 09/12/2026
- **Nhánh tổng hợp:** `staging` (từ commit `6667d6a` đến `6d5820d`)
- **Tổng số thay đổi chính:** 10 commit chức năng / 5 Pull Request đã merge (`#20`, `#21`, `#22`, `#24`, `#25`)
- **Thành viên đóng góp:** Bình (`Lai Binh`), Huy Hoàng (`HuyHoang4477`), Nguyễn Quang Huy (`huyvnnb`)

---

## 1. Tóm Tắt Điều Hành (Executive Summary)

Trong 2 tuần qua, nhóm đã hoàn thiện đồng bộ cả **tính năng người dùng cuối**, **nghiên cứu & tích hợp Machine Learning**, **chuẩn hóa quy trình kiểm thử tự động (CI/CD)** và **kiểm toán bảo mật toàn diện** cho hệ thống **AI Event Search (AES)**:

1. **Hoàn thiện tính năng Xuất Báo cáo (Report Export — PR #25):** Hỗ trợ xuất báo cáo điều tra và tổng quan SOC sang các định dạng **PDF** (hỗ trợ đầy đủ tiếng Việt), **Markdown**, **JSON** và **Safe CSV** (chống CSV Formula Injection), lưu snapshot bất biến có kiểm chứng toàn vẹn `SHA-256` và ghi nhật ký kiểm toán (`audit_log`).
2. **Tích hợp Machine Learning ở chế độ Shadow Mode & Bộ kịch bản Demo tấn công (PR #24):** Triển khai pipeline đánh giá holdout độc lập (IP-holdout và Leave-one-dataset-out), xây dựng runtime ML Shadow tách biệt hoàn toàn khỏi cảnh báo/LLM, kèm script sinh log tấn công tổng hợp an toàn cho 4 nguồn dữ liệu.
3. **Chốt Đặc tả Phạm vi Detection Benchmark (PR #22):** Chuẩn hóa bài toán thực nghiệm trên 3 nhóm kỹ thuật MITRE ATT&CK (`T1046`, `T1110`, `T1078`) với ma trận so sánh 4 bộ phát hiện (`Rule-based`, `Statistical MAD`, `Isolation Forest`, `Hybrid 2/3`).
4. **Hạ tầng vận hành & Kiểm thử tự động (PR #20, #22, #25):** Tự động migrate ClickHouse (bao gồm nâng cấp IPv4 → IPv6), hoàn thiện thu thập/chuẩn hóa log SSH trên Linux, thiết lập đầy đủ 3 luồng GitHub Actions CI (**Unit Test**, **Integration Test**, **Playwright E2E**), và bổ sung trang Giới thiệu/Hướng dẫn (`/gioi-thieu`).
5. **Kiểm toán Lỗi & Bảo mật Toàn diện (`bug_audit.md`):** Rà soát toàn bộ codebase trước giai đoạn hoàn thiện, phát hiện và phân loại **39 lỗi** (5 Critical, 14 High, 15 Medium, 5 Low) kèm bằng chứng tái hiện và hướng khắc phục cụ thể cho sprint tiếp theo.

---

## 2. Chi Tiết Các Hạng Mục Đã Thực Hiện

### 2.1. Tính năng Xuất Báo cáo (Report Export) & Kiểm thử E2E (`f688e3d` — PR #25)
- **Cơ sở dữ liệu & Toàn vẹn dữ liệu:**
  - Thêm migration `database/postgres/014_reports.sql` tạo bảng `soc_reports` lưu snapshot báo cáo bất biến theo `tenant_id`, gắn khóa ngoại `runs`/`sessions` và mã băm `content_sha256`.
  - Mọi thao tác tạo/tải báo cáo và xuất CSV đều được ghi nhận vào `audit_log` (`action = 'report_export'`).
- **Backend (`app/reports/`, `app/api/routes_reports.py`):**
  - Dựng báo cáo tất định trực tiếp từ dữ liệu đã lưu trong `runs` và `/api/dashboard/overview` (không gọi lại LLM khi xuất), đảm bảo 7 phần chuẩn: Metadata, Executive Summary, Query Transparency (SQL đã duyệt & kiểm duyệt), Results, MITRE Findings, Recommendations và Integrity (`SHA-256`).
  - Triển khai `renderers.py` hỗ trợ xuất **PDF** trực tiếp bằng `reportlab` kèm bộ font `DejaVuSans` hỗ trợ đầy đủ dấu tiếng Việt, **Markdown**, **JSON**, và **Safe CSV** (UTF-8 BOM, tự động escape ký tự đầu ô `=`, `+`, `-`, `@`, `\t`, `\r` để chống Formula Injection).
  - Tách bạch rõ khối `ML Shadow` trong báo cáo tổng quan với nhãn quan sát (*Shadow / Observational, không tạo cảnh báo*).
- **Frontend (`frontend/src/app/reports/`, `search`, `dashboard`, `audit`):**
  - Bổ sung trang quản lý lịch sử báo cáo `/reports` (xem metadata, mã `SHA-256` và tải lại theo định dạng mong muốn).
  - Tích hợp nút **Xuất báo cáo** trên từng lượt điều tra hoàn tất tại `/search`, nút **Xuất báo cáo tổng quan** tại `/dashboard`, và nút **Xuất CSV an toàn** tại `/audit`.
- **Kiểm thử:**
  - Thêm bộ unit test `tests/test_reports_unit.py`.
  - Thiết lập kiểm thử End-to-End với **Playwright** (`frontend/e2e/smoke.spec.mjs`, `frontend/playwright.config.mjs`) và workflow CI `.github/workflows/e2e.yml`.

---

### 2.2. Nghiên cứu, Thẩm định & Tích hợp Machine Learning Shadow Mode (`062189c` — PR #24)
- **Tích hợp tài nguyên nghiên cứu & Tự thẩm định mô hình:**
  - Đưa notebook nghiên cứu đa domain (`notebooks/Unified_SOC_AllInOne_Colab.ipynb`) và model registry cho 6 domain (`network`, `dns`, `authentication`, `cloud`, `web`, `process`) vào kho lưu trữ để minh bạch hóa quá trình đối chiếu.
  - Xây dựng 2 script đánh giá độc lập chống rò rỉ dữ liệu cho domain **Network** (LightGBM, 12 đặc trưng):
    - **IP-holdout** (`scripts/evaluate_unified_network_holdout.py`): tách hoàn toàn `source_ip` giữa train/val/test → đạt Precision **87,90%**, Recall **95,20%**, F1 **91,40%**, FPR **1,13%** (trên 64.707 windows test).
    - **Leave-one-dataset-out** (`scripts/evaluate_unified_network_dataset_holdout.py`): giữ nguyên từng bộ UWF làm tập test độc lập → cửa sổ 30s đạt F1 **48,8%**, FPR trung bình **4,09%** (dao động 0,01%–13,18% giữa các fold); cửa sổ 10s đạt F1 **46,4%**, FPR **6,07%**.
  - **Kết luận khoa học khách quan:** Mô hình Network hiện **chưa đạt cổng FPR để bật cảnh báo chính thức (beta/production)**, do đó nhóm áp dụng thiết kế **Shadow Mode quan sát** để đo phân phối điểm thực tế mà không làm nhiễu kết luận của Security Agent hay analyst.
- **Triển khai Runtime ML Shadow an toàn:**
  - Thêm module `app/ml/registry.py` (allowlist, kiểm tra metadata/checksum) và `app/ml/scorer.py` (truy vấn aggregate cửa sổ 30s, không đọc log thô) cùng model candidate `models/registry/network/LightGBM/v2.1.0-shadow/`.
  - Thêm bảng ClickHouse riêng `soc.soc_ml_shadow_scores` (`database/clickhouse/09_ml_shadow.sql`, `ReplacingMergeTree`, TTL 30 ngày, phân quyền & row policy cách ly theo `tenant_id`).
  - Mặc định tắt (`ML_SHADOW_ENABLED=false`), vận hành thủ công qua CLI `scripts/run_ml_shadow.py` và hiển thị khu vực thống kê ML Shadow tách biệt trên `/dashboard`.
- **Bộ kịch bản Demo tấn công tổng hợp (`scripts/demo_attacks/demo_attack_scenarios.py`):**
  - Tạo log mô phỏng an toàn (không phát traffic mạng thật, dùng dải IP tài liệu) cho 4 nguồn: `sshd_auth` (SSH Brute Force), `winsec_logon` (Event ID 4625), `pfsense_fw` (Port Scan 60 cổng/30s), `apache_access` (Web Path Scan 55 đường dẫn 404).
  - Hỗ trợ nạp trực tiếp vào pipeline AES và chạy chấm điểm ML Shadow để kiểm chứng luồng end-to-end.

---

### 2.3. Đặc tả Phạm vi Detection Benchmark (`8110be6` — PR #22)
- Xây dựng tài liệu `docs/detection_benchmark_scope.md` chuẩn hóa giao thức thực nghiệm cho giai đoạn đánh giá tiếp theo:
  - Chốt 3 nhóm use case MITRE ATT&CK và các biến thể: **T1046** (Vertical Scan, Horizontal Scan, Web Path Scan), **T1110** (`T1110.001` Password Guessing, `T1110.003` Password Spraying) và **T1078** (Valid Accounts với cửa sổ lookback 60 phút).
  - Định nghĩa ma trận so sánh 4 bộ phát hiện trên cùng split và ground truth độc lập: **D1 Rule-based**, **D2 Statistical (Median/MAD)**, **D3 Machine Learning (Isolation Forest)** và **D4 Hybrid (biểu quyết đa số 2/3)**.
  - Quy định chiến lược dữ liệu (Lab tự thu thập, OTRF/Mordor, CIC-IDS2017, LANL) và tách bạch khâu Detection với khâu Investigation (DeepSeek API + RAG).

---

### 2.4. Tự động hóa Hạ tầng, Collector SSH Linux & CI/CD (`6667d6a`, `2a38fc8`, `d87ee7d`, `803e150`, `77f7fae`)
- **ClickHouse Auto-Migrate & Nâng cấp IPv6 (`app/data/auto_migrate.py`, `scripts/migrate_b12.py`):**
  - Tự động kiểm tra và đồng bộ schema ClickHouse mỗi khi backend khởi động; tự phát hiện bảng cũ còn kiểu `IPv4` để chạy nâng cấp lên `IPv6` an toàn, tránh lỗi `TYPE_MISMATCH` khi các thành viên pull code mới.
  - Bổ sung `.gitattributes` chuẩn hóa ký tự xuống dòng (LF/CRLF) giữa môi trường Windows và Linux.
- **Thu thập & Chuẩn hóa Log SSH Linux (`collector/sshd.py`, `mappings/sources/sshd_auth.yaml`):**
  - Sửa lỗi thu thập và đồng bộ biểu thức ánh xạ log `sshd` trên Linux để đảm bảo các sự kiện đăng nhập thành công/thất bại chuẩn hóa đúng về ECS.
- **Hệ thống CI/CD trên GitHub Actions:**
  - Thêm `.github/workflows/unit.yml` (chạy unit test Python) và `.github/workflows/integration.yml` (khởi chạy PostgreSQL/ClickHouse và kiểm thử tích hợp).
  - Đồng bộ lại toàn bộ bộ test (`tests/conftest.py`, `test_api.py`, `test_ingest_api.py`, `test_collector_agent.py`, `test_graph.py`, `test_security_agent.py`, ...).
- **Cải thiện Giao diện & Cấu hình phát triển:**
  - Thêm trang **Giới thiệu & Hướng dẫn sử dụng** (`/gioi-thieu`) và tích hợp điều hướng trên giao diện chính (`app-shell.jsx`, `login`, `page.jsx`).
  - Chuẩn hóa `.env.example`, `.env.auth.example`, mở rộng CORS chấp nhận cả `localhost` và `127.0.0.1`, thêm cảnh báo trên trang `/collectors` khi URL thu thập đang trỏ về `localhost`.

---

### 2.5. Kiểm toán Lỗi & Bảo mật Toàn diện (`8efc2aa` — `bug_audit.md`)
- Rà soát toàn bộ Backend, Collector, Schema CSDL, Docker, Frontend và Bộ kiểm thử (tại commit `819690d`).
- **Kết quả thống kê:**

| Mức độ | Tổng số lỗi | Đã tái hiện thực tế (Verified) | Phát hiện qua phân tích tĩnh (Static) |
| :--- | :---: | :---: | :---: |
| **Critical** | **5** | 4 | 1 |
| **High** | **14** | 8 | 6 |
| **Medium** | **15** | 8 | 7 |
| **Low** | **5** | 5 | 0 |
| **Tổng cộng** | **39** | **25** | **14** |

- **Các nhóm lỗi trọng yếu cần ưu tiên xử lý ngay (Critical):**
  1. `BUG-001` – `BUG-003`: Khả năng vượt rào kiểm duyệt SQL lớp 3 (Guardrail) làm lộ cột văn bản thô (`message`), vượt sàn k-anonymity hoặc vượt ràng buộc thời gian thông qua hàm bọc bí danh, subquery hoặc tráo tên bảng khi sửa tay SQL (`node_revalidate_edit`).
  2. `BUG-004`: Lỗ hổng SQL Injection trong công cụ `get_time_bounds` của Data Agent.
  3. `BUG-005`: Nguy cơ xung đột `session_id` xuyên tenant và lỗ hổng IDOR cùng tenant trên các endpoint Sessions/Runs/Audit.
- Ngoài ra đã ghi nhận cụ thể các lỗi mức High ảnh hưởng trực tiếp tới vận hành/demo như: lỗi luồng Sửa SQL chặn nhầm `COUNT(*)`, lỗi Google OIDC production hardcode cổng `:8000`, lỗi mở lại phiên lịch sử hiển thị trống, lỗi drilldown lấy nhầm mốc thời gian tenant `acme`, và lỗi `CHECK` thiếu `'xml'` trên bảng `data_sources`.

---

## 3. Lịch Sử Commit Chi Tiết (25/11/2026 – 09/12/2026)

| Ngày | Commit | PR | Tác giả | Nội dung chính | Quy mô thay đổi |
| :--- | :--- | :---: | :--- | :--- | :--- |
| 25/11/2026 | `6667d6a` | #20, #21 | Bình | Tự động migrate ClickHouse khi khởi động (`auto_migrate.py`), chuẩn hóa `.gitattributes` | 45 file (+3.490 / -3.418) |
| 26/11/2026 | `2a38fc8` | — | Bình | Sửa env mẫu, CORS nhận `localhost` & `127.0.0.1`, cảnh báo URL collector trỏ localhost | 6 file (+27 / -4) |
| 26/11/2026 | `d87ee7d` | — | Bình | Thêm GitHub Actions CI cho Unit Tests và Integration Tests | 2 file (+122) |
| 27/11/2026 | `803e150` | — | Huy Hoàng | Thêm trang Giới thiệu/Hướng dẫn (`/gioi-thieu`), sửa nâng cấp IPv6 ClickHouse, chuẩn hóa log SSH | 16 file (+763 / -51) |
| 28/11/2026 | `77f7fae` | #22 | Bình | Đồng bộ CI/test suite và hoàn thiện thu thập log SSH trên Linux | 15 file (+334 / -227) |
| 28/11/2026 | `8110be6` | #22 | Bình | Viết đặc tả phạm vi Detection Benchmark (`docs/detection_benchmark_scope.md`) | 1 file (+114) |
| 06/12/2026 | `062189c` | #24 | Nguyễn Quang Huy | Tích hợp ML Shadow Mode, đánh giá holdout Network & script demo tấn công tổng hợp | 68 file (+13.704 / -40) |
| 09/12/2026 | `f688e3d` | #25 | Bình | Tính năng Xuất Báo cáo (PDF/MD/JSON), Safe CSV và kiểm thử Playwright E2E CI | 27 file (+2.466 / -158) |
| 09/12/2026 | `8efc2aa` | — | Huy Hoàng | Báo cáo kiểm toán lỗi & bảo mật toàn diện (`bug_audit.md` — 39 lỗi) | 1 file (+944) |

---

## 4. Kế Hoạch Ưu Tiên Cho Giai Đoạn Tiếp Theo

1. **Khắc phục triệt để các lỗi Critical & High từ `bug_audit.md`:**
   - Gia cố SQL Guardrail lớp 3 (`BUG-001` → `BUG-003`) và vá SQL Injection tại `get_time_bounds` (`BUG-004`).
   - Khóa chặt cách ly `session_id` theo tenant/user (`BUG-005`) và sửa các lỗi UX/demo mức High (`BUG-006` → `BUG-012`, `BUG-019`).
   - Bật lại kiểm tra ESLint/TypeScript khi build Frontend (`BUG-036`) và sửa 3 unit test bị ảnh hưởng CRLF trên Windows (`BUG-035`).
2. **Triển khai thực nghiệm theo `docs/detection_benchmark_scope.md`:**
   - Xây dựng inventory dữ liệu và bộ kịch bản có nhãn độc lập cho `T1046`, `T1110`, `T1078`.
   - Hoàn thiện đối chiếu 4 detector (`D1`–`D4`) và tổng hợp bảng kết quả thực nghiệm (Precision, Recall, F1, FPR, Detection Latency) phục vụ báo cáo khóa luận/đồ án.
3. **Hoàn thiện kiểm chứng ML Shadow:**
   - Thu thập thêm telemetry mạng thực tế để kiểm chứng đầy đủ feature parity 12 đặc trưng cho Network; xử lý các blocker artifact (như `tfidf.joblib` cho Web/Process) nếu mở rộng domain.

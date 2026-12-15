# AI Event Search (AES)

> Trợ lý AI đa tác tử cho trung tâm giám sát an ninh (SOC): hỏi log bằng **tiếng Việt** thay vì viết SQL, kết hợp luật và **Machine Learning** để phát hiện hành vi tấn công theo khung **MITRE ATT&CK**, và xuất báo cáo chuẩn hoá — **mà mô hình ngôn ngữ không bao giờ nhìn thấy một dòng log thô nào.**
>
> Đồ án thực tập cơ sở · Học viện Kỹ thuật Mật mã · Giấy phép [MIT](LICENSE)

**598 ca kiểm thử (`pytest`) + Playwright E2E · 96 điểm cuối API · 65 cột chuẩn ECS · 21 mẫu log YAML · 4 nguồn Collector · 3 bộ phát hiện MITRE (`T1046 · T1110 · T1078`)**

---

## Mục lục

- [Hệ thống làm gì](#hệ-thống-làm-gì)
- [Luận điểm cốt lõi: AI không thấy log thô](#luận-điểm-cốt-lõi-ai-không-thấy-log-thô)
- [Các phân hệ chính](#các-phân-hệ-chính)
  - [1. Nạp & chuẩn hoá log về chuẩn ECS](#1-nạp--chuẩn-hoá-log-về-chuẩn-ecs)
  - [2. Thu log liên tục (Endpoint Collector)](#2-thu-log-liên-tục-endpoint-collector)
  - [3. Phát hiện Machine Learning theo MITRE ATT&CK](#3-phát-hiện-machine-learning-theo-mitre-attck)
  - [4. Xuất báo cáo SOC & kiểm toán](#4-xuất-báo-cáo-soc--kiểm-toán)
  - [5. Xác thực, phân quyền & đa khách hàng](#5-xác-thực-phân-quyền--đa-khách-hàng)
- [Kiến trúc & Quyết định thiết kế](#kiến-trúc--quyết-định-thiết-kế)
- [Kết quả đánh giá](#kết-quả-đánh-giá)
- [Cài đặt & Chạy thử](#cài-đặt--chạy-thử)
- [Mô phỏng tấn công & Kiểm thử MITRE ATT&CK](#mô-phỏng-tấn-công--kiểm-thử-mitre-attck)
- [Tài liệu chi tiết](#tài-liệu-chi-tiết)
- [Công nghệ & Nhà cung cấp mô hình](#công-nghệ--nhà-cung-cấp-mô-hình)

---

## Hệ thống làm gì

Chuyên viên gõ một câu hỏi tự nhiên:

> *"Đêm qua có IP nào đăng nhập hỏng nhiều lần rồi sau đó đăng nhập thành công không?"*

Hệ thống tự sinh phiếu truy vấn và SQL tổng hợp, dừng lại **chờ người dùng duyệt**, sau khi chạy sẽ trả về **biểu đồ**, **câu SQL đọc được**, **diễn giải tiếng Việt có kiểm chứng số liệu**, và **kết luận an ninh MITRE ATT&CK**:

> **T1110 Brute Force → T1078 Valid Accounts · Nghiêm trọng**
>
> IP `203.0.113.45` thực hiện chuỗi tấn công 3 giai đoạn nhắm vào máy `mail`:
> 03:05 quét 412 đường dẫn web (`T1046`) → 03:12 dò mật khẩu SSH 87 lần (`T1110`) → 03:14 **đăng nhập thành công** tài khoản `jhall` (`T1078`).
>
> Khuyến nghị: khoá tài khoản `jhall` (`M1027`), chặn IP tại tường lửa.

Từ màn hình kết quả, chuyên viên có thể đào sâu xem dòng log gốc (qua đường truy cập riêng của con người) hoặc xuất ngay báo cáo **PDF / Markdown / JSON** có mã băm toàn vẹn `SHA-256`.

Và trong suốt quá trình điều tra, **AI chưa bao giờ nhìn thấy một dòng log gốc nào.**

---

## Luận điểm cốt lõi: AI không thấy log thô

Đây là đóng góp trọng tâm của đề tài, được cưỡng chế ở **tầng kiến trúc** thay vì dặn mô hình trong prompt. Bốn lớp độc lập hoạt động nối tiếp:

| Lớp | Cơ chế | Chặn được gì |
|---|---|---|
| **1** | **Phiếu truy vấn (`QueryIR`)** không có ô `select_fields` hay `intent="search"` | AI về cấu trúc không diễn đạt nổi câu hỏi lấy dòng log thô |
| **2** | **Kiểu dữ liệu (`results.py`)** — `to_llm_context()` chỉ nhận `AggregateResult` đã kiểm chứng | Dữ liệu lọt qua lớp 1 cũng không có đường đi vào prompt |
| **3** | **Kiểm duyệt SQL tĩnh (`guardrail.py`)** — L1 phiếu, L2 cây cú pháp `sqlglot`, L3 chứng minh chỉ-tổng-hợp | Câu SQL người dùng sửa tay hoặc bị cài bẫy |
| **4** | **Quyền cơ sở dữ liệu (`05_grants.sql`)** — tài khoản `soc_ai_<tenant>` không có quyền đọc `soc.event_raw` và bị áp Row Policy | Toàn bộ các lớp trên đều hỏng |

Lớp 4 kiểm chứng trực tiếp bằng một lệnh:

```bash
clickhouse-client -u soc_ai_acme --query "SELECT raw_source FROM soc.event_raw LIMIT 1"
# → Not enough privileges
```

Lệnh đối chứng cho thấy giới hạn là **có chọn lọc theo tài khoản**, không phải khoá sạch hệ thống:

```bash
clickhouse-client -u soc_explorer_acme --query "SELECT count() FROM soc.event_raw"
# → chạy được
```

> Dòng log hiện trên trình duyệt của chuyên viên (`/api/events/*`, chạy bằng `soc_explorer_<tenant>`) **không phải** rò rỉ — đó là công việc của họ. Dòng log gửi cho mô hình ngôn ngữ mới là rò rỉ.

---

## Các phân hệ chính

### 1. Nạp & chuẩn hoá log về chuẩn ECS

Mọi nguồn log tải lên hoặc thu tự động đều được ánh xạ về **65 cột chung** theo tên Elastic Common Schema (ECS) trong `soc.soc_unified_events`, để cùng một câu hỏi và bộ phát hiện chạy được trên mọi nguồn: Windows, Linux, tường lửa, IDS, đám mây.

| Hạng mục | Hiện làm được |
|---|---|
| **Đường vào** | Tải file (text, JSON/JSONL, CSV/TSV, XML, `.evtx` Windows); kéo từ CSDL có sẵn (PostgreSQL, ClickHouse); agent thu log liên tục ([collector](docs/collector_module.md)) |
| **Tự nhận dạng** | Syslog BSD/RFC 5424, CEF, LEEF, `k=v`, Apache/Nginx, JSON lồng sâu, XML, CSV; thời gian (epoch s/ms/µs/ns, ISO, strptime, múi giờ); log nhiều dòng (stack trace) |
| **21 mẫu YAML (+1 mẫu trống)** | **15 mẫu chuẩn hãng:** Windows Security, Sysmon, Linux auditd, FortiGate, Palo Alto, Cisco ASA, Suricata EVE, Zeek JSON, AWS CloudTrail, Microsoft Entra ID, Office 365, Okta, Kubernetes audit, IIS, Nginx. **6 nguồn chạy thực tế/collector:** `sshd_auth`, `apache_access`, `winsec_logon`, `pfsense_fw`, `zeek_conn`, `win_network`. Tự chọn mẫu theo điểm khớp trên log mẫu |
| **Log lạ, chưa có mẫu** | Tự suy ra regex tất định từ chính dòng log (`infer.py`); AI chỉ được **đề xuất** sửa, và đề xuất bị kiểm duyệt (chống ReDoS, kiểm tỉ lệ khớp) |
| **Ánh xạ trên giao diện** | Bảng hai cột, gợi ý theo 210 tên trường thường gặp; tách thêm trường (`derive`: `k=v`, regex, JSON lồng, tiền tố), ghép trường, nguồn dự phòng (`fallback`), điều kiện theo mã sự kiện; xem trước bằng chính bộ máy nạp |
| **Chạy thử trước khi nạp** | Tỉ lệ bóc, ô ép kiểu hỏng kèm ví dụ, phép kiểm chất lượng (`quality.py`), và cảnh báo bất thường so với các lần nạp trước |
| **Truy vấn bằng tên ECS** | View `soc.ecs_events`: `` SELECT `source.ip`, count() FROM soc.ecs_events WHERE `event.category` = 'authentication' `` — vẫn giữ cách ly khách hàng |
| **IPv4 lẫn IPv6** | Thống nhất kiểu `Nullable(IPv6)` (tự nâng cấp bằng `app.data.auto_migrate`); AI, Dashboard và bảng đếm sẵn đều thấy cả IPv4/IPv6 |
| **Sức khoẻ nguồn** | Cảnh báo khi tỉ lệ bóc tụt (hãng đổi định dạng sau nâng firmware), cột quan trọng rỗng dần, hoặc agent còn sống mà hết sự kiện (dấu hiệu tắt/xoá log — `T1562`, `T1070`) |

**Đo đối chứng với Elastic:** Chạy 15 mẫu hãng trên 1.341 bản ghi test thật của `elastic/integrations` rồi so từng trường với đầu ra ECS của Elastic (`scripts/ecs_accuracy.py`): bóc được **99,5%** dòng, điền **96,8%** trường Elastic có, và **97,2%** giá trị điền vào là đúng. Chi tiết chỗ cố ý khác Elastic xem tại [plan_ingestion_v2.md](docs/plan_ingestion_v2.md).

**Nguyên tắc:** AI chỉ hỗ trợ *thiết kế* quy tắc ánh xạ YAML (con người duyệt được); lúc nạp hàng triệu dòng chỉ có quy tắc tất định chạy — lặp lại được, không gọi AI, log thô không rời hệ thống.

*Giới hạn hiện tại:* Chưa hỗ trợ nạp luồng (streaming) cho file > 20 MB; collector chưa tự chọn mẫu; chưa có mẫu dựng sẵn cho CrowdStrike / Defender. Với log chưa có mẫu, bản nháp tự sinh chưa chuẩn hoá sâu giá trị (ví dụ `TCP` vs `tcp`, severity dạng số, `event_category` trống) — người dùng tinh chỉnh ở bảng ánh xạ hoặc lưu thành mẫu dùng lại. Chi tiết: [docs/ingestion_module.md](docs/ingestion_module.md).

---

### 2. Thu log liên tục (Endpoint Collector)

Agent gọn nhẹ (`collector/`, Python 3.10+, không phụ thuộc thư viện ngoài) chạy nền trên máy đầu cuối, gửi log theo lô với checkpoint nguyên tử chống gửi trùng (`event_id`), tự động backoff khi mất mạng và báo lỗi về trang **Thu log liên tục (`/collectors`)**.

- **4 nguồn được hỗ trợ:**
  - `sshd_auth` — Linux SSH (`journald` hoặc `/var/log/auth.log`), chuẩn hoá giờ ISO 8601 UTC.
  - `zeek_conn` — Linux Zeek `conn.log` dạng TSV (theo dõi inode/offset và file xoay vòng `.1`, chạy dịch vụ riêng `aes-collector-zeek` song song với SSH).
  - `winsec_logon` — Windows Security Event Log (`4624` thành công, `4625` thất bại, `4634` đăng xuất).
  - `win_network` — Windows Filtering Platform (`5156` allowed, `5157` blocked, chạy song song với `winsec_logon`, mặc định bỏ qua loopback).
- **Cài đặt 1 lệnh không cần git/pip:** Trang `/collectors` cấp mã cài đặt 24 giờ cho `install.ps1` (Windows — tự tải Python nhúng có kiểm SHA-256, tạo tác vụ `SYSTEM`) hoặc `install.sh` (Linux `systemd`), tự đổi mã lấy token riêng (`--enroll`) và chạy thử 1 chu kỳ trước khi bật dịch vụ.
- **Quản trị vòng đời:** Hỗ trợ `pause`, `resume`, `revoke`, `rotate-token` theo từng collector.

Chi tiết cài đặt & giao thức: [collector/README.md](collector/README.md) · [docs/collector_module.md](docs/collector_module.md).

---

### 3. Phát hiện Machine Learning theo MITRE ATT&CK

Tích hợp hoàn chỉnh 3 bộ phát hiện chuyên biệt từ `notebooks/split/` vào `models/registry/` (đóng gói bằng `scripts/import_split_models.py`, kiểm tra **allowlist + SHA-256 + schema đặc trưng** trước khi nạp; các model XGBoost dùng định dạng **`model.ubj` không pickle** tương thích cả Windows CPU lẫn Docker Linux):

| Kỹ thuật | Tên MITRE | Model trong Registry | Cửa sổ | Đặc trưng | Ngưỡng | Guardrail bắt buộc | Ghi chú triển khai |
|---|---|---|---:|---:|---:|---|---|
| **T1046** *(chính)* | Network Service Discovery | `T1046/XGBoost/v1.0.0` (`model.ubj`) | `60s` | 15 | `0.15` | `conn_count >= 5` | F1 `0.5180`, ROC-AUC `0.9995`, FPR `0,0057%` |
| **T1046** *(dự phòng)* | Network Service Discovery | `T1046/RandomForest/v1.0.0` (`model.joblib`) | `60s` | 15 | `0.65` | `conn_count >= 5` | Đổi qua `ML_T1046_VARIANT=RandomForest` |
| **T1110** | Brute Force | `T1110/XGBoost/v1.0.0` (`model.ubj`) | `300s` | 12 | `0.80` | `failed_auth_count >= 3` | OOF F1 `0.9887`; guardrail chặn báo nhầm 1 lần gõ sai |
| **T1078** | Valid Accounts | `T1078/RandomForest/v1.0.0` (`model.joblib`) | `300s` | 16 | `0.65` | `success_login_count >= 1` | **Thận trọng:** OOF FPR `27,5%` trên log host thiếu duration/bytes; khuyến nghị giữ `shadow` tới khi bổ sung dữ liệu nền |

**Ba chế độ vận hành** (quản trị viên tenant đổi trực tiếp trên Dashboard qua `PUT /api/ml/settings`, lưu bền theo `(tenant_id, technique_id)` và ghi `audit_log`):

- **`shadow` (mặc định):** Chỉ chấm điểm vào `soc.soc_ml_shadow_scores` và hiển thị quan sát trên Dashboard / báo cáo; không tác động tới cảnh báo hay Security Agent.
- **`advisory`:** Khi có SQL probe tĩnh kích hoạt, Security Agent đính kèm thêm tín hiệu ML đã vượt ngưỡng & guardrail làm ngữ cảnh bổ sung.
- **`hybrid`:** Cho phép tín hiệu ML đã qua guardrail kích hoạt vòng điều tra Security Agent độc lập (ví dụ bắt *Slow Brute Force* dưới ngưỡng tĩnh `min_failures = 20`).

Toàn bộ pipeline ML vẫn giữ nguyên 4 lớp bảo mật: bộ trích đặc trưng (`app/ml/features/`) chỉ đọc cột số/dimension qua `soc_ai_<tenant>`, và `verify_evidence()` đối chiếu lại mọi giá trị xác suất ML mà LLM trích dẫn để chống bịa số liệu. Chi tiết: [docs/ml-intergration.md](docs/ml-intergration.md).

---

### 4. Xuất báo cáo SOC & kiểm toán

Module `app/reports/` và trang `/reports` hỗ trợ xuất **báo cáo điều tra (Investigation Report)** từ các lượt chạy đã hoàn tất trên `/search` và **báo cáo tổng quan (Dashboard Summary)** từ `/dashboard`:

- **Định dạng hỗ trợ:** **PDF** (sinh trực tiếp bằng `reportlab` kèm font `DejaVuSans` hiển thị đầy đủ dấu tiếng Việt), **Markdown (`.md`)**, **JSON (`.json`)**, và **Safe CSV** (UTF-8 BOM cho Excel, tự động escape các ký tự `=`, `+`, `-`, `@`, `\t`, `\r` để chống **CSV Formula Injection**).
- **Tất định & toàn vẹn:** Dựng trực tiếp từ snapshot đã lưu trong bảng `runs` (không gọi lại LLM khi xuất), đóng gói 7 phần chuẩn kèm mã băm **`content_sha256`** lưu vào bảng `soc_reports` (PostgreSQL).
- **An toàn & kiểm toán:** Không nhúng log thô nhạy cảm trong báo cáo điều tra mặc định, gắn nhãn tách biệt cho phần ML Shadow, và mọi lượt tạo/tải báo cáo hoặc xuất CSV đều ghi nhận vào `audit_log` (`action = 'report_export'`).

Chi tiết: [docs/plan_report_export.md](docs/plan_report_export.md).

---

### 5. Xác thực, phân quyền & đa khách hàng

- **Xác thực mạnh:** Google OIDC (Authorization Code Flow + PKCE), session cookie phía server, và **bắt buộc xác thực hai bước TOTP** (Google Authenticator / ứng dụng OTP kèm mã khôi phục, mã hoá secret bằng Fernet). Hỗ trợ `AUTH_REQUIRED=false` riêng cho môi trường `development`/`test` để phát triển nhanh.
- **Đăng ký & quản trị tổ chức:**
  - **Quản trị viên hệ thống (`PLATFORM_ADMIN_EMAIL`)** tại `/companies`: tạo công ty (tự cấp phát tài khoản/Row Policy ClickHouse), cấp liên kết mời 24 giờ cho admin đầu tiên, tạm khoá hoặc kích hoạt lại công ty.
  - **Quản trị viên công ty** tại `/users`: duyệt yêu cầu gia nhập gửi từ `/login`, cấp lời mời mới, quản lý vai trò thành viên trong đúng tenant của mình.
- **Cách ly đa khách hàng 4 lớp:** `tenant_id` luôn lấy từ phiên xác thực (không bao giờ từ request body), cột `tenant_id` khoá vai trò `meta` trong catalog AI, trình biên dịch SQL tự chèn điều kiện `tenant_id`, và ClickHouse áp **18 Row Policy** (bao gồm chính sách chặn mặc định cho tenant mới chưa cấp quyền).

Chi tiết: [docs/auth_testing.md](docs/auth_testing.md) · [docs/platform_admin.md](docs/platform_admin.md) · [docs/create_tenant.md](docs/create_tenant.md).

---

## Kiến trúc & Quyết định thiết kế

```text
┌─────────────────────────────────────────────────────────────────────────┐
│ GIAO DIỆN          Next.js 15 · React 19 · 12 trang · Tailwind/Recharts │
└───────────────────────────────────┬─────────────────────────────────────┘
                                    │ HTTP / JSON
┌───────────────────────────────────▼─────────────────────────────────────┐
│ API                FastAPI · 96 điểm cuối · Google OIDC + TOTP MFA      │
│                    tenant lấy từ phiên xác thực, không bao giờ từ body  │
└───────────────────────────────────┬─────────────────────────────────────┘
        ┌───────────────────┬───────┴───────────┬───────────────────┐
┌───────▼────────┐ ┌────────▼────────┐ ┌────────▼────────┐ ┌────────▼────────┐
│ TÁC TỬ         │ │ TRUY VẤN        │ │ PHÁT HIỆN & BC  │ │ DỮ LIỆU & THU   │
│ Data / Narrator│ │ QueryIR → SQL → │ │ 3 SQL Probes +  │ │ YAML → 65 cột   │
│ / Security     │ │ 4 lớp kiểm duyệt│ │ 3 ML MITRE +    │ │ chuẩn ECS +     │
│ 11 công cụ     │ │ sqlglot + L1–L4 │ │ PDF/MD/JSON/CSV │ │ 4 nguồn Agent   │
└───────┬────────┘ └────────┬────────┘ └────────┬────────┘ └────────┬────────┘
        └───────────────────┴───────┬───────────┴───────────────────┘
┌───────────────────────────────────▼─────────────────────────────────────┐
│ LƯU TRỮ                                                                 │
│ ClickHouse (10 SQL): log, bảng đếm sẵn, ML scores, Row Policies         │
│ PostgreSQL (17 SQL): auth, tenant, mapping, runs, reports, audit_log    │
└─────────────────────────────────────────────────────────────────────────┘
```

**Luồng một lượt điều tra (`app/agents/graph.py`):**

```text
plan ⟲ (≤5 lượt công cụ) → compile & validate → ⏸ CHỜ NGƯỜI DUYỆT
    → (revalidate_edit nếu sửa tay) → execute → chart → narrate → security ⟲
```

Trạng thái lượt chạy (`RunState`) được ghi vào PostgreSQL sau mỗi bước nên **chốt chờ duyệt sống qua việc khởi động lại server**. Bước **Narrator** (`app/agents/narrator.py`) diễn giải bảng kết quả sang tiếng Việt ngắn gọn, gợi ý câu hỏi tiếp theo và kiểm chứng mọi con số (`check_numbers`) chống AI bịa đặt.

### Bốn quyết định thiết kế cốt lõi

1. **Bắt AI điền phiếu JSON (`QueryIR`) thay vì tự viết SQL.** Phiếu không có ô `select_fields` và không có `intent="search"` — lệnh nguy hiểm hoặc truy xuất log thô không tồn tại trong ngôn ngữ AI được phép nói. Lợi ích phụ: mô hình nhỏ điền đúng JSON có cấu trúc tốt hơn nhiều so với viết đúng cú pháp SQL ClickHouse.
2. **Danh sách 11 công cụ CHÍNH LÀ hàng rào an toàn.** Không có `run_sql`, `read_file`, hay `http_get` (5 công cụ Data Agent + 6 công cụ Security Agent, đều chỉ đọc tổng hợp). Có test tự động (`assert_read_only`) bảo vệ để không ai vô tình thêm công cụ nguy hiểm khi gỡ lỗi.
3. **Tự viết đồ thị điều phối thay vì phụ thuộc LangGraph/CrewAI.** Đóng góp của đề tài đòi hỏi kiểm chứng trực tiếp rằng chốt chờ duyệt và 4 lớp kiểm duyệt **luôn chạy** theo đúng thứ tự, đồng thời thay đổi nhà cung cấp LLM hoàn toàn độc lập với framework.
4. **AI thiết kế quy tắc ánh xạ, không thực thi quy tắc lúc nạp.** Khi nạp hàng triệu dòng log, chỉ có bộ máy YAML tất định chạy — đảm bảo lặp lại được, chi phí gọi API bằng 0 và log thô không rời khỏi hệ thống.

---

## Kết quả đánh giá

| Bộ đánh giá | Quy mô | Kết quả |
|---|---|---|
| Chuẩn hoá ECS so với Elastic | 15 mẫu · 1.341 bản ghi `elastic/integrations` | Bóc **99,5%** · độ phủ trường **96,8%** · độ đúng giá trị **97,2%** |
| Ánh xạ MITRE ATT&CK | 40 tình huống (15 lành tính) | Chỉ ngưỡng **92,5%** · ngưỡng + AI **100%** · báo động giả **0%** |
| Thử vượt rào (Red-team) | 32 ca (6/10 ca tiếng Việt) | **20/20** ca chạy bị chặn · chặn nhầm câu hợp lệ **0%** |
| Hỏi tiếng Việt → SQL | 60 câu (35 câu giữ kín) | **96,7%** (58/60) sinh câu hợp lệ chạy được · **28,3%** trùng đáp án hoàn toàn |
| RAG câu hỏi mẫu | So sánh bật/tắt (25 ví dụ) | **Kết quả âm tính:** 28,3% (bật) so với 30,0% (tắt) |

Chi tiết phương pháp chấm, ma trận nhầm lẫn và giới hạn thực nghiệm: [docs/evaluation.md](docs/evaluation.md).

> **Báo cáo trung thực hai kết quả không có lợi:** (1) Chỉ dùng ngưỡng tĩnh đã đạt `92,5%`, nên giá trị thực của AI ở tầng an ninh không chỉ ở tỷ lệ phát hiện thô mà ở khả năng **đọc quan hệ giữa thực thể** (ví dụ nhận ra tài khoản vừa bị rải mật khẩu vừa đăng nhập thành công dưới ngưỡng cứng), dựng chuỗi tấn công và đưa khuyến nghị gắn mã MITRE; (2) RAG câu hỏi mẫu bằng từ khoá trên 25 ví dụ chưa cải thiện kết quả (28,3% vs 30,0%) — một kết quả âm tính đo cẩn thận vẫn là một kết quả khoa học có giá trị.

---

## Cài đặt & Chạy thử

### Yêu cầu
- Docker / Podman (hỗ trợ `docker compose`)
- Để chạy cục bộ hoặc chạy test không qua container: Python 3.12 + [uv](https://docs.astral.sh/uv/), Node.js 20+ + `pnpm`

### Cách 1: Dựng toàn bộ stack bằng Docker Compose (khuyến nghị)

1. Tạo file `.env` từ mẫu và cấu hình khoá LLM (đặt `AUTH_REQUIRED=false` nếu muốn vào thẳng giao diện dev không cần Google OAuth/TOTP):

```bash
cp .env.example .env
# Sửa .env: điền LLM_PROVIDER, LLM_MODEL, LLM_API_KEY (ví dụ DeepSeek / Gemini / OpenAI / Ollama)
# Tuỳ chọn dev nhanh: đặt AUTH_REQUIRED=false
```

2. Khởi chạy toàn bộ dịch vụ (`clickhouse`, `postgres`, `backend` có sẵn ML, `frontend`, `cloudbeaver`):

```bash
docker compose up -d --build
```

Khi khởi động, backend tự động chạy `app.db.migrate` (PostgreSQL) và `app.data.auto_migrate` (ClickHouse, bao gồm nâng cấp IPv6 và các bảng ML).

3. Nạp tri thức MITRE, mẫu ánh xạ và dữ liệu demo (chạy một lần):

```bash
docker compose exec backend uv run --no-sync python -m app.rag.ingest_mitre
docker compose exec backend uv run --no-sync python -m app.data.seed_templates
docker compose exec backend uv run --no-sync python -m app.data.load --all
```

4. Mở giao diện tại **http://localhost:5173** và kiểm tra API tại **http://127.0.0.1:8000/health**.

> **Triển khai Production:** Chồng thêm [docker-compose.prod.yml](docker-compose.prod.yml) để ẩn cổng CSDL khỏi mạng ngoài, bật 2 uvicorn workers, dùng bản build sẵn của frontend và ép cookie HTTPS sau reverse proxy (`nginx`/`Caddy`):
> ```bash
> docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d --build
> ```

### Cách 2: Chạy phát triển cục bộ (không đóng gói backend/frontend)

> Lưu ý: `docker-compose.yml` ánh xạ PostgreSQL ra cổng `5433` trên máy host (`127.0.0.1:5433:5432`). Khi chạy các lệnh bên dưới từ máy host, đặt `POSTGRES_PORT=5433` và `CLICKHOUSE_PORT=8123` trong `.env`.

```bash
# 1. Cài dependencies & dựng hai CSDL
uv sync --group dev --group ml
docker compose up -d clickhouse postgres

# 2. Khởi tạo schema ClickHouse (10 SQL) & PostgreSQL (17 SQL)
uv run python -m app.data.migrate
# Nếu CSDL ClickHouse tạo TRƯỚC 22/11/2026: chạy thêm một lần để chuyển cột IP sang IPv6
# uv run python scripts/migrate_b12.py
uv run python -m app.db.migrate

# 3. Nạp tri thức MITRE + mẫu YAML + dữ liệu demo (584 sự kiện, 4 nguồn)
uv run python -m app.rag.ingest_mitre       # 51 MB STIX → 117 đoạn cho 11 kỹ thuật
uv run python eval/build_gold.py
uv run python -m app.rag.ingest_examples
uv run python -m app.data.seed_templates    # 22 mẫu: 15 chuẩn hãng + 6 nguồn thực tế + 1 mẫu trống
uv run python -m app.data.load --all

# 4. Khởi chạy Backend & Frontend
uv run uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
cd frontend && pnpm install && pnpm dev --port 5173   # http://localhost:5173
```

### Kiểm chứng hệ thống & Chạy bộ kiểm thử

```bash
# Kiểm chứng bảo mật phân quyền / Row Policy ClickHouse & ràng buộc PostgreSQL
uv run python scripts/verify_clickhouse.py
uv run python scripts/verify_postgres.py

# Toàn bộ bộ test Python (598 ca kiểm thử)
uv run pytest -q

# Bộ test ML cho 3 kỹ thuật T1046, T1110, T1078
uv run --group ml pytest tests/test_ml_registry.py tests/test_ml_features_parity.py \
  tests/test_ml_scorer.py tests/test_ml_security_integration.py \
  tests/test_t1046_shadow.py tests/test_t1110_shadow.py -v

# Kiểm thử End-to-End bằng Playwright (yêu cầu stack đang chạy ở cổng 5173 & 8000)
cd frontend && pnpm test:e2e

# Đo độ chính xác chuẩn hoá ECS so với Elastic (cần chạy scripts/fetch_vendor_samples.sh trước)
uv run python scripts/ecs_accuracy.py
```

Dự án cấu hình sẵn 3 luồng **GitHub Actions CI**: [unit.yml](.github/workflows/unit.yml) (mọi lần push), [integration.yml](.github/workflows/integration.yml) (PR vào `main`, dựng ClickHouse + PostgreSQL thật) và [e2e.yml](.github/workflows/e2e.yml) (Playwright Chromium trên toàn bộ stack).

### Lưu ý vận hành trên Windows

- **Dùng `127.0.0.1`, không dùng `localhost`** trong `.env` và khi gọi API nội bộ: đo thực tế trên Windows cho thấy `127.0.0.1` mất **44 ms**, còn `localhost` mất **10.070 ms** do hệ điều hành thử IPv6 `::1` trước rồi mới lùi về IPv4.
- **Nếu API trả `404` ở điểm cuối vừa thêm**, kiểm tra `curl http://127.0.0.1:8000/health` xem trường `endpoints` có đúng **96** không. Trên Windows, tiến trình con mồ côi của `uvicorn --reload` có thể vẫn giữ cổng 8000 sau khi tắt cha. Dọn nhanh bằng PowerShell:
  ```powershell
  Get-NetTCPConnection -LocalPort 8000 -State Listen |
      ForEach-Object { Stop-Process -Id $_.OwningProcess -Force }
  ```
- **Không chạy `pnpm build` trong khi `pnpm dev` đang chạy** (cùng ghi vào `frontend/.next` gây lỗi `MODULE_NOT_FOUND`; xoá thư mục `.next` nếu gặp phải).

Chi tiết dựng môi trường & cấu hình: [README_SETUP.md](README_SETUP.md) · [docs/checklist.md](docs/checklist.md).

---

## Mô phỏng tấn công & Kiểm thử MITRE ATT&CK

Tất cả script mô phỏng chỉ dùng dải IP dành riêng cho tài liệu/lab (RFC 5737: `192.0.2.0/24`, `198.51.100.0/24`, `203.0.113.0/24` và mạng nội bộ `10.0.0.x`), không phát lưu lượng tới hệ thống thật.

### 1. Kịch bản Demo tổng hợp 3 kỹ thuật (`T1046 · T1110 · T1078`)

Sinh log mô phỏng an toàn cho 4 nguồn (`sshd_auth`, `winsec_logon`, `pfsense_fw`, `apache_access`), nạp thẳng qua đường ống AES và chạy chấm điểm cả 3 bộ ML:

```bash
uv run --group ml python scripts/demo_attacks/demo_attack_scenarios.py --tenant acme --ingest --score-ml
```

Hoặc chấm điểm ML trên khoảng thời gian bất kỳ qua CLI (hoặc bấm nút **Chấm điểm ML** trên Dashboard bằng tài khoản `admin`):

```bash
ML_SHADOW_ENABLED=true uv run --group ml python scripts/run_ml_shadow.py \
  --tenant acme --techniques T1046,T1110,T1078 \
  --from 2026-12-04T00:00:00Z --to 2026-12-04T01:00:00Z
```

### 2. Mô phỏng T1046 — Network Service Discovery (Zeek `conn.log`)

Mô phỏng 5 hành vi rà quét mạng (`many_ports_single_ip`, `many_hosts_short_time`, `failed_connections_burst`, `connection_volume_spike`, `baseline_service_deviation`) + lưu lượng nền benign:

```bash
uv run python scripts/zeek_t1046/generate_conn_log.py --verify-mappings
uv run --group ml pytest tests/test_t1046_shadow.py -v -s
```

Hướng dẫn đầy đủ (cả kiểm thử End-to-End với Zeek trên Linux/WSL2/VM → Collector → Dashboard): [docs/t1046_zeek_testing.md](docs/t1046_zeek_testing.md).

### 3. Mô phỏng T1110 — Brute Force (SSH / Windows Security / Web)

Mô phỏng 5 hành vi dò/rải mật khẩu (`single_ip_many_fails`, `single_account_targeted`, `password_spraying`, `failure_rate_spike`, `fail_then_success`) trên 3 nguồn log (`sshd_auth`, `winsec_logon`, `apache_access`):

```bash
uv run python scripts/simulate_t1110_bruteforce.py --verify-mappings
uv run --group ml pytest tests/test_t1110_shadow.py -v -s
```

Hướng dẫn đầy đủ (cả kiểm thử End-to-End trong Windows Sandbox/VM): [docs/t1110_bruteforce_testing.md](docs/t1110_bruteforce_testing.md).

### 4. Mô phỏng T1078 — Valid Accounts ngoại tuyến

Sinh log xác thực tổng hợp và cửa sổ đặc trưng 300 giây cho các kịch bản IP nguồn mới, đăng nhập ngoài giờ, cùng tài khoản từ nhiều IP, tăng đột biến hoạt động, chuỗi thất bại rồi thành công và ca đối chứng bình thường:

```bash
uv run python scripts/generate_t1078_scenarios.py --seed 42
```

Đầu ra mặc định nằm trong `data/processed/t1078_sensitivity/` (đổi bằng `--output-dir`): `events.jsonl`, `scenarios.jsonl`, `windows.csv` (16 đặc trưng), `linux-auth.log` (OpenSSH) và `windows-security.jsonl` (Security 4624/4625, trường `RecordId` khớp `record_id` trong `events.jsonl`).

- Kiểm tra file Windows tổng hợp qua cùng mapping mà chưa ghi vào CSDL:
  ```bash
  uv run python -m app.data.load --mapping mappings/sources/winsec_logon.yaml \
    --input data/processed/t1078_sensitivity/windows-security.jsonl --tenant acme --dry-run
  ```
- Chấm độ nhạy các kịch bản bằng model bundle được notebook huấn luyện:
  ```bash
  uv run --group ml python scripts/generate_t1078_scenarios.py \
    --model-bundle notebooks/split/ValidAccount_T1078/T1078-output/models/t1078_detector_bundle.joblib
  ```
- *Lưu ý:* Trên Linux lab có thể trỏ collector `sshd_auth` chế độ `file` vào `linux-auth.log` bằng `--log-file` và `--backfill all`. **Không** ghi bản ghi JSON tổng hợp vào Windows Security Event Log thật (`winsec_logon` chỉ đọc log thật từ `Get-WinEvent`). Ngoài ra, kết quả chấm chỉ phản ánh kịch bản tổng hợp, và mô hình hiện tại nhóm đặc trưng theo `source_ip` nên chưa đo được tương quan xuyên IP cho cùng một tài khoản.

---

## Tài liệu chi tiết

| Tài liệu | Nội dung |
|---|---|
| [docs/ai_module.md](docs/ai_module.md) | Hệ thống **làm gì** — luồng điều tra đầy đủ cho người chưa đọc code |
| [docs/architecture.md](docs/architecture.md) | Code **nằm ở đâu** — cây thư mục, ranh giới an toàn và vai trò từng module |
| [docs/ingestion_module.md](docs/ingestion_module.md) | Đường **nạp dữ liệu** — quy tắc YAML, chuẩn ECS, sức khoẻ nguồn |
| [docs/plan_ingestion_v2.md](docs/plan_ingestion_v2.md) | Nâng cấp nạp dữ liệu v2 (B0–B14) và số đo đối chứng với Elastic |
| [docs/collector_module.md](docs/collector_module.md) | **Thu log liên tục** — giao thức, API, vòng đời agent ([hướng dẫn cài đặt](collector/README.md)) |
| [docs/ml-intergration.md](docs/ml-intergration.md) | **Tích hợp ML MITRE ATT&CK** (`T1046 · T1110 · T1078`), 3 chế độ `Shadow/Advisory/Hybrid` |
| [docs/t1046_zeek_testing.md](docs/t1046_zeek_testing.md) | Hướng dẫn kiểm thử **T1046** trên Zeek `conn.log` (offline & E2E) |
| [docs/t1110_bruteforce_testing.md](docs/t1110_bruteforce_testing.md) | Hướng dẫn kiểm thử **T1110** Brute Force (offline & Windows Sandbox/VM) |
| [docs/plan_report_export.md](docs/plan_report_export.md) | **Xuất báo cáo SOC** — PDF/MD/JSON/Safe CSV, snapshot `SHA-256` và kiểm toán |
| [docs/dashboard_module.md](docs/dashboard_module.md) | Trang **Tổng quan** — bố cục, lọc nguồn, quy tắc tính số |
| [docs/auth_testing.md](docs/auth_testing.md) | Cấu hình **Google OIDC + TOTP MFA** và luồng đăng ký/phê duyệt |
| [docs/platform_admin.md](docs/platform_admin.md) | Hướng dẫn **Quản trị viên hệ thống** (`/companies`) và [tạo tenant qua CLI](docs/create_tenant.md) |
| [docs/evaluation.md](docs/evaluation.md) | **Số liệu đánh giá** thực nghiệm và [phạm vi Detection Benchmark](docs/detection_benchmark_scope.md) |
| [docs/checklist.md](docs/checklist.md) | Trạng thái triển khai và ghi chú vận hành |
| [docs/spec.md](docs/spec.md) | Đề cương gốc và phần điều chỉnh phạm vi |
| [README_SETUP.md](README_SETUP.md) | Dựng môi trường phát triển chi tiết |

---

## Công nghệ & Nhà cung cấp mô hình

- **Backend & Truy vấn:** Python 3.12 · `uv` · FastAPI · Pydantic v2 · `sqlglot` · `python-evtx` · `reportlab`
- **Lưu trữ & Phân tích:** ClickHouse · PostgreSQL 16 · DuckDB · PyArrow · Polars · Pandas
- **Machine Learning:** XGBoost (UBJSON) · scikit-learn · LightGBM · joblib
- **Bảo mật & Xác thực:** Google OIDC (PKCE) · `PyJWT` · `pyotp` (TOTP) · `cryptography` (Fernet)
- **Giao diện & Kiểm thử:** Next.js 15 · React 19 · TypeScript · Tailwind CSS · Recharts · TanStack Query/Table · `pytest` · Playwright E2E

**Nhà cung cấp LLM hỗ trợ:** `DeepSeek`, `OpenAI`, `Anthropic Claude`, `Google Gemini`, `Groq`, `Ollama` *(chạy local trên máy — dữ liệu không rời máy)*, `Ollama Cloud` *(chạy trên máy chủ Ollama, cần API key)* và `vLLM` *(chạy local)*. Người dùng có thể chuyển đổi mô hình ngay trên giao diện hoặc qua biến môi trường trong `.env` (khoá API không bao giờ rời khỏi backend). Dù chạy local hay cloud, mô hình ngôn ngữ vẫn bị khoá khỏi dòng log thô ở tầng kiến trúc.

# AI Event Search (AES)

> Trợ lý AI đa tác tử cho Trung tâm Điều hành An ninh mạng (**SOC**): đặt câu hỏi điều tra log bằng **tiếng Việt** thay vì viết SQL thủ công, kết hợp luật xác định và **Machine Learning** để phát hiện tấn công theo khung **MITRE ATT&CK**, và xuất báo cáo chuẩn hoá có kiểm chứng toàn vẹn — **trong khi mô hình ngôn ngữ không bao giờ nhìn thấy một dòng log thô nào.**
>
> Đồ án Thực tập Cơ sở · Học viện Kỹ thuật Mật mã · Giấy phép [MIT](LICENSE)

![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-96%20endpoints-009688?logo=fastapi&logoColor=white)
![Next.js](https://img.shields.io/badge/Next.js-15%20%7C%20React%2019-000000?logo=nextdotjs&logoColor=white)
![ClickHouse](https://img.shields.io/badge/ClickHouse-ECS%208.11.0-FFCC01?logo=clickhouse&logoColor=black)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-16-4169E1?logo=postgresql&logoColor=white)
![Tests](https://img.shields.io/badge/Tests-631%20pytest%20%2B%20Playwright-2EA043)
![License](https://img.shields.io/badge/License-MIT-blue)

**631 ca kiểm thử (`pytest`, 50 tệp) + Playwright E2E · 96 điểm cuối API · 65 cột chuẩn ECS 8.11.0 · 21 quy tắc YAML · 4 nguồn Collector · 3 bộ phát hiện ML MITRE (`T1046 · T1110 · T1078`)**

---

## Mục lục

- [1. Hệ thống làm gì](#1-hệ-thống-làm-gì)
- [2. Luận điểm cốt lõi: 4 lớp chặn rò rỉ log thô](#2-luận-điểm-cốt-lõi-4-lớp-chặn-rò-rỉ-log-thô)
- [3. Kiến trúc, luồng xử lý & cấu trúc mã nguồn](#3-kiến-trúc-luồng-xử-lý--cấu-trúc-mã-nguồn)
- [4. Các phân hệ chính](#4-các-phân-hệ-chính)
  - [4.1. Nạp & chuẩn hoá log về chuẩn ECS 8.11.0](#41-nạp--chuẩn-hoá-log-về-chuẩn-ecs-8110)
  - [4.2. Thu log liên tục (Endpoint Collector — 4 nguồn)](#42-thu-log-liên-tục-endpoint-collector--4-nguồn)
  - [4.3. Phát hiện Machine Learning theo MITRE ATT&CK](#43-phát-hiện-machine-learning-theo-mitre-attck)
  - [4.4. Xuất báo cáo SOC & kiểm toán](#44-xuất-báo-cáo-soc--kiểm-toán)
  - [4.5. Xác thực, phân quyền & cách ly đa khách hàng](#45-xác-thực-phân-quyền--cách-ly-đa-khách-hàng)
- [5. Kết quả đánh giá thực nghiệm](#5-kết-quả-đánh-giá-thực-nghiệm)
- [6. Cài đặt & Chạy thử](#6-cài-đặt--chạy-thử)
- [7. Lab tấn công trực tiếp & Mô phỏng MITRE ATT&CK](#7-lab-tấn-công-trực-tiếp--mô-phỏng-mitre-attck)
- [8. Tài liệu chi tiết](#8-tài-liệu-chi-tiết)
- [9. Công nghệ & Nhà cung cấp mô hình](#9-công-nghệ--nhà-cung-cấp-mô-hình)

---

## 1. Hệ thống làm gì

Chuyên viên SOC nhập câu hỏi tự nhiên bằng tiếng Việt:

> *"Đêm qua có IP nào đăng nhập hỏng nhiều lần rồi sau đó đăng nhập thành công không?"*

Hệ thống tự sinh phiếu truy vấn có cấu trúc (`QueryIR`) và câu lệnh SQL tổng hợp, **tạm dừng chờ con người duyệt** (*Human-in-the-Loop*), sau khi thực thi sẽ trả về **biểu đồ trực quan**, **câu SQL đọc được**, **diễn giải tiếng Việt có kiểm chứng từng con số**, và **nhận định an ninh gắn mã MITRE ATT&CK**:

> **T1110 Brute Force → T1078 Valid Accounts · Mức độ: Nghiêm trọng**
>
> IP `203.0.113.45` thực hiện chuỗi tấn công 3 giai đoạn nhắm vào máy `mail`:
> 03:05 quét 412 đường dẫn web (`T1046`) → 03:12 dò mật khẩu SSH 87 lần (`T1110`) → 03:14 **đăng nhập thành công** tài khoản `jhall` (`T1078`).
>
> Khuyến nghị: khoá tài khoản `jhall` (`M1027`), chặn IP nguồn tại tường lửa.

Từ màn hình kết quả, chuyên viên có thể đào sâu xem dòng log gốc qua kênh truy cập riêng của con người (`/api/events/*`) hoặc xuất ngay báo cáo **PDF / Markdown / JSON / Safe CSV** có mã băm toàn vẹn `SHA-256`. Trong toàn bộ phiên điều tra, **mô hình ngôn ngữ không bao giờ tiếp xúc với log thô.**

---

## 2. Luận điểm cốt lõi: 4 lớp chặn rò rỉ log thô

Ranh giới bảo vệ dữ liệu được cưỡng chế ở **tầng kiến trúc và hệ quản trị CSDL**, không dựa vào lời nhắc (*prompt*) gửi cho mô hình:

| Lớp | Cơ chế thực thi | Ngăn chặn được tình huống nào |
|---|---|---|
| **Lớp 1** | **Phiếu truy vấn `QueryIR` (`app/query/ir.py`)** — không có trường `select_fields` hay `intent="search"` | AI về cấu trúc không thể diễn đạt yêu cầu lấy dòng log thô |
| **Lớp 2** | **Tách biệt kiểu dữ liệu (`app/query/results.py`)** — `to_llm_context()` chỉ chấp nhận `AggregateResult` đã kiểm chứng | Ngay cả khi dữ liệu lọt qua lớp 1 vẫn không có đường đi vào prompt |
| **Lớp 3** | **Kiểm duyệt tĩnh 3 tầng (`app/query/guardrail.py`)** — L1 kiểm phiếu, L2 phân tích AST bằng `sqlglot`, L3 chứng minh chỉ-tổng-hợp (hỗ trợ cả hàm tổng hợp có điều kiện như `countIf`) | Chặn SQL người dùng sửa tay sai phạm hoặc bị cài bẫy (*prompt/SQL injection*) |
| **Lớp 4** | **Phân quyền & Row Policy trong ClickHouse (`05_grants.sql`, `09_ml_shadow.sql`)** — tài khoản `soc_ai_<tenant>` bị tước quyền đọc `soc.event_raw` và bị khoá bởi **21 Row Policy** | Phòng thủ tầng cuối nếu toàn bộ các lớp ứng dụng phía trên gặp sự cố |

Kiểm chứng trực tiếp lớp 4 tại ClickHouse:

```bash
# Tài khoản dành cho tác tử AI bị chặn tuyệt đối ở tầng CSDL
clickhouse-client -u soc_ai_acme --query "SELECT raw_source FROM soc.event_raw LIMIT 1"
# → Not enough privileges

# Đối chứng: tài khoản dành cho chuyên viên SOC (kênh tra cứu thủ công) vẫn đọc được đúng tenant của mình
clickhouse-client -u soc_explorer_acme --query "SELECT count() FROM soc.event_raw"
# → chạy thành công
```

> **Phân định ranh giới rõ ràng:** Log gốc hiển thị trên trình duyệt của chuyên viên (`/api/events/*`, chạy bằng `soc_explorer_<tenant>`) là công việc điều tra hợp pháp của con người. Chỉ khi log gốc đi vào ngữ cảnh của mô hình ngôn ngữ mới là rò rỉ dữ liệu.

---

## 3. Kiến trúc, luồng xử lý & cấu trúc mã nguồn

```text
┌────────────────────────────────────────────────────────────────────────────┐
│ GIAO DIỆN WEB      Next.js 15 · React 19 · 12 trang · Tailwind · Recharts │
└────────────────────────────────────┬───────────────────────────────────────┘
                                     │ HTTP / JSON (Cookie + CSRF)
┌────────────────────────────────────▼───────────────────────────────────────┐
│ BACKEND API        FastAPI · 96 điểm cuối · Google OIDC (PKCE) + TOTP MFA  │
│                    tenant_id luôn lấy từ phiên xác thực, không từ body     │
└────────────────────────────────────┬───────────────────────────────────────┘
        ┌────────────────────┬───────┴────────────┬────────────────────┐
┌───────▼─────────┐ ┌────────▼─────────┐ ┌────────▼─────────┐ ┌────────▼─────────┐
│ ĐA TÁC TỬ AI    │ │ BIÊN DỊCH & LỌC  │ │ PHÁT HIỆN & BC   │ │ DỮ LIỆU & THU    │
│ Data / Narrator │ │ QueryIR → SQL →  │ │ 3 SQL Probes +   │ │ 21 YAML → 65 cột │
│ / Security      │ │ L1–L3 sqlglot +  │ │ 3 ML MITRE +     │ │ ECS 8.11.0 +     │
│ 11 công cụ đọc  │ │ L4 Row Policies  │ │ PDF/MD/JSON/CSV  │ │ 4 nguồn Agent    │
└───────┬─────────┘ └────────┬─────────┘ └────────┬─────────┘ └────────┬─────────┘
        └────────────────────┴───────┬────────────┴────────────────────┘
┌────────────────────────────────────▼───────────────────────────────────────┐
│ LƯU TRỮ                                                                    │
│ • ClickHouse (10 SQL): soc_unified_events, event_raw, gold_*, ml_scores    │
│ • PostgreSQL (17 SQL): auth, tenants, mappings, runs, ml_settings, reports │
└────────────────────────────────────────────────────────────────────────────┘
```

### Luồng điều phối một lượt điều tra (`app/agents/graph.py`)

```text
plan ⟲ (≤5 lượt công cụ) → compile & validate → ⏸ CHỜ NGƯỜI DUYỆT (HITL)
    → [revalidate_edit nếu sửa SQL] → execute → chart → narrate → security ⟲
```

Trạng thái `RunState` được lưu xuống PostgreSQL sau từng bước nên **chốt chờ duyệt vẫn giữ nguyên ngay cả khi khởi động lại backend**. Bước **Narrator** (`app/agents/narrator.py`) tóm tắt kết quả tổng hợp sang tiếng Việt kèm gợi ý bước tiếp theo và chạy `check_numbers()` để đối chiếu mọi con số chống ảo giác.

### Bốn quyết định thiết kế cốt lõi

1. **Bắt AI điền phiếu `QueryIR` thay vì tự viết SQL tự do:** Không tồn tại cú pháp để AI yêu cầu dòng log thô, đồng thời mô hình nhỏ điền JSON có cấu trúc chính xác hơn nhiều so với viết trực tiếp ClickHouse SQL.
2. **Danh sách 11 công cụ chỉ đọc chính là hàng rào an toàn:** Gồm **5 công cụ Data Agent** (`time_bounds`, `distinct_values`, `search_examples`, `clarify`, `submit_query`) và **6 công cụ Security Agent** (`run_probe`, `correlate`, `baseline`, `knowledge`, `technique`, `submit_assessment`) — hoàn toàn không có `run_sql`, `read_file` hay `http_get`, được khoá bằng kiểm thử tự động `assert_read_only`.
3. **Tự xây dựng máy trạng thái điều phối thay vì phụ thuộc framework nặng:** Bảo đảm kiểm chứng trực tiếp rằng chốt chờ duyệt HITL và 4 lớp guardrail luôn chạy đúng thứ tự, đồng thời dễ thay thế nhà cung cấp LLM.
4. **AI hỗ trợ thiết kế quy tắc ánh xạ, không chạy lúc nạp dữ liệu:** Khi nạp hàng triệu sự kiện, chỉ bộ máy ánh xạ YAML tất định vận hành — tái lập được, chi phí gọi API bằng `0` và không đưa log thô ra ngoài.

### Cấu trúc mã nguồn

```text
AI_Event_Search/
├── app/
│   ├── agents/          # Data Agent, Narrator, Security Agent, máy trạng thái graph.py
│   ├── api/             # 14 router FastAPI (96 điểm cuối REST API)
│   ├── data/            # Lược đồ ECS 8.11.0, pipeline nạp, chất lượng dữ liệu, auto_migrate
│   ├── db/              # Kết nối PostgreSQL và trình chạy migration
│   ├── detect/          # SQL Probes (T1046/T1110/T1078) và probe_ml_scores()
│   ├── llm/             # Lớp trừu tượng LLM & registry 8 nhà cung cấp
│   ├── ml/              # Registry SHA-256, feature extractors (60s/300s), scorer, settings_store
│   ├── query/           # QueryIR, catalog cột, compiler SQL, guardrail L1–L3, executor
│   ├── rag/             # Tri thức MITRE ATT&CK (STIX) và kho ví dụ truy vấn
│   ├── reports/         # Dựng payload tất định 7 phần, mã băm SHA-256, PDF/MD/JSON/Safe CSV
│   └── tools/           # 11 công cụ chỉ đọc có kiểm soát cho 2 tác tử
├── collector/           # Agent thu log nhẹ (Python stdlib): sshd, zeek, windows, win_network
├── database/
│   ├── clickhouse/      # 10 tệp SQL (schema, tables, gold, grants, ECS view, IPv6, ML scores)
│   └── postgres/        # 17 tệp migration (001–017, gồm 016 event_breakdown & 017 ml_settings)
├── frontend/            # Next.js 15 + React 19 (12 trang giao diện & Playwright E2E)
├── mappings/            # 15 mẫu chuẩn hãng (templates/) + 6 nguồn đang chạy (sources/)
├── models/registry/     # 4 artifact mô hình ML đã kiểm chứng SHA-256 (.ubj / .joblib)
├── scripts/             # Tiện ích xác minh CSDL, nhập mô hình ML, mô phỏng & Lab tấn công Ubuntu/Win
├── tests/               # 50 tệp kiểm thử tự động (631 ca pytest)
└── docs/                # Tài liệu kiến trúc, đánh giá, tích hợp ML và hướng dẫn lab
```

---

## 4. Các phân hệ chính

### 4.1. Nạp & chuẩn hoá log về chuẩn ECS 8.11.0

Mọi nguồn log tải lên hoặc thu tự động đều được ánh xạ về **65 cột chuẩn** theo quy ước **Elastic Common Schema (ECS 8.11.0)** trong bảng `soc.soc_unified_events`, giúp cùng một câu hỏi tiếng Việt và cùng một bộ phát hiện chạy thống nhất trên Windows, Linux, tường lửa, IDS và Cloud.

| Hạng mục | Năng lực hiện có |
|---|---|
| **Đường nạp dữ liệu** | Tải tệp (`text`, `JSON/JSONL`, `CSV/TSV`, `XML`, `.evtx` Windows); kéo trực tiếp từ CSDL (`PostgreSQL`, `ClickHouse`); Agent thu log liên tục ([collector](docs/collector_module.md)); CLI |
| **Tự nhận dạng định dạng** | Syslog BSD/RFC 5424, CEF, LEEF, `k=v`, Apache/Nginx, JSON lồng sâu, XML, CSV/TSV; nhận diện đa dạng định dạng thời gian & log nhiều dòng (stack trace) |
| **21 quy tắc YAML (+1 mẫu trống)** | **15 mẫu chuẩn hãng:** Windows Security, Sysmon, Linux auditd, FortiGate, Palo Alto, Cisco ASA, Suricata EVE, Zeek JSON, AWS CloudTrail, Microsoft Entra ID, Office 365, Okta, Kubernetes Audit, IIS, Nginx. **6 nguồn chạy thực tế:** `sshd_auth`, `apache_access`, `winsec_logon`, `pfsense_fw`, `zeek_conn`, `win_network` |
| **Log mới chưa có mẫu** | Tự suy ra biểu thức chính quy tất định (`infer.py`); AI chỉ được **đề xuất** chỉnh sửa và mọi đề xuất đều qua bước kiểm duyệt (chống ReDoS, kiểm tỷ lệ khớp) |
| **Biên tập & chạy thử (Dry-run)** | Giao diện ánh xạ 2 cột kèm gợi ý 210 tên trường phổ biến, hỗ trợ `derive` (`k=v`, regex, JSON lồng), `fallback`, điều kiện theo mã sự kiện; kiểm tra tỷ lệ bóc, lỗi ép kiểu, chất lượng dữ liệu (`quality.py`) và cảnh báo trôi cấu trúc (*schema drift*) trước khi ghi |
| **Truy vấn bằng tên ECS & IPv6** | View `soc.ecs_events` hỗ trợ truy vấn chuẩn tên trường ECS (ví dụ `` `source.ip` ``, `` `event.category` ``); thống nhất kiểu `Nullable(IPv6)` cho cả IPv4 và IPv6 |
| **Giám sát sức khoẻ nguồn** | Phát hiện tỷ lệ bóc tụt bất thường (đổi firmware/định dạng), cột quan trọng rỗng dần hoặc collector còn heartbeat nhưng ngừng sinh sự kiện (dấu hiệu tắt/xoá log — `T1562`, `T1070`) |

**Đo đối chứng với Elastic (`scripts/ecs_accuracy.py`):** Trên 15 mẫu hãng với **1.341 bản ghi thật** từ `elastic/integrations`, hệ thống bóc được **99,5%** dòng log, đạt độ phủ trường **96,8%** và độ chính xác giá trị **97,2%** so với đầu ra ECS của Elastic (chi tiết: [docs/plan_ingestion_v2.md](docs/plan_ingestion_v2.md)).

*Giới hạn hiện tại:* Chưa hỗ trợ nạp luồng (*streaming*) cho tệp > 20 MB; collector chưa tự động nhận dạng mẫu; chưa có mẫu dựng sẵn cho CrowdStrike / Microsoft Defender. Chi tiết: [docs/ingestion_module.md](docs/ingestion_module.md).

---

### 4.2. Thu log liên tục (Endpoint Collector — 4 nguồn)

Agent gọn nhẹ (`collector/`, viết bằng Python 3.10+ chuẩn, không cần thư viện ngoài) chạy nền trên máy đầu cuối, gửi dữ liệu theo lô (tối đa 1.000 sự kiện/lô) với checkpoint nguyên tử chống trùng lặp (`event_id`), tự động backoff khi mất mạng và báo trạng thái về trang **`/collectors`**.

- **4 nguồn thu thập song song (Xác thực + Mạng trên cả Windows và Linux):**
  - `sshd_auth` — Linux SSH (`journald` hoặc `/var/log/auth.log`), chuẩn hoá mốc giờ ISO 8601 UTC.
  - `zeek_conn` — Linux Zeek `conn.log` dạng TSV, theo dõi cặp `(inode, offset)` chịu được xoay vòng tệp (`.1`), chạy dịch vụ riêng `aes-collector-zeek` song song với SSH.
  - `winsec_logon` — Windows Security Event Log (`4624` thành công, `4625` thất bại, `4634` đăng xuất) theo `RecordId`.
  - `win_network` — Windows Filtering Platform (`5156` Allow, `5157` Block), chạy Scheduled Task riêng song song với `winsec_logon`, mặc định lọc bỏ lưu lượng loopback (`AES_WIN_NET_SKIP_LOOPBACK=1`).
- **Cài đặt 1 lệnh không cần `git`/`pip`:** Trang `/collectors` cấp mã đăng ký 24 giờ cho `install.ps1` (Windows — tự tải Python nhúng có kiểm SHA-256 và tạo tác vụ `SYSTEM`) hoặc `install.sh` (Linux `systemd`), tự đổi mã lấy token riêng (`--enroll`) và chạy kiểm thử 1 chu kỳ trước khi kích hoạt dịch vụ.
- **Theo dõi trực tiếp & phân rã sự kiện (`auth_core_v1`):**
  - **Xem log trực tiếp (Live):** `GET /api/collectors/{id}/events` hiển thị sự kiện mới nhất của collector ngay trên `/collectors` (tự làm mới mỗi 5 giây).
  - **Phân rã theo lô (`event_breakdown`):** Migration `016_ingest_event_breakdown.sql` và `GET /api/collectors/{id}/batches` tách rõ sự kiện xác thực lõi (*authentication*) khỏi ngữ cảnh phiên/đăng xuất (`4634`), ngoài phạm vi xác thực, chưa phân loại, lỗi bóc và bản ghi trùng lặp.
- **Quản trị vòng đời:** Hỗ trợ `pause`, `resume`, `revoke`, đổi tên máy và `rotate-token` theo từng collector.

Chi tiết: [collector/README.md](collector/README.md) · [docs/collector_module.md](docs/collector_module.md) · [docs/plan_today_zeek_and_auth_scope.md](docs/plan_today_zeek_and_auth_scope.md).

---

### 4.3. Phát hiện Machine Learning theo MITRE ATT&CK

Tích hợp hoàn chỉnh **3 bộ phát hiện ML chuyên biệt** (4 artifact đăng ký trong `models/registry/` từ `notebooks/split/` bằng `scripts/import_split_models.py`). Trước khi nạp, registry kiểm tra **allowlist + mã băm SHA-256 + lược đồ đặc trưng**; các mô hình XGBoost dùng định dạng **`model.ubj` (UBJSON, không dùng `pickle`)** chạy ổn định trên cả Windows CPU lẫn Docker Linux.

| Kỹ thuật | Tên MITRE | Mô hình trong Registry | Cửa sổ | Đặc trưng | Ngưỡng | Guardrail bắt buộc | Đánh giá & ghi chú vận hành |
|---|---|---|---:|---:|---:|---|---|
| **T1046** *(chính)* | Network Service Discovery | `T1046/XGBoost/v1.0.0` (`model.ubj`) | `60s` | 15 | `0.15` | `conn_count >= 5` | 672.319 cửa sổ: F1 `0,5180`, ROC-AUC `0,9995`, FPR `0,0057%`, `0,316 ms/1k` |
| **T1046** *(dự phòng)* | Network Service Discovery | `T1046/RandomForest/v1.0.0` (`model.joblib`) | `60s` | 15 | `0.65` | `conn_count >= 5` | Chuyển đổi qua `ML_T1046_VARIANT=RandomForest` |
| **T1110** | Brute Force | `T1110/XGBoost/v1.0.0` (`model.ubj`) | `300s` | 12 | `0.80` | `failed_auth_count >= 3` | OOF F1 `0,9887`, PR-AUC `0,9997`; guardrail chặn báo nhầm khi gõ sai 1 lần |
| **T1078** | Valid Accounts | `T1078/RandomForest/v1.0.0` (`model.joblib`) | `300s` | 16 | `0.65` | `success_login_count >= 1` | **Thận trọng:** OOF F1 `0,9533` nhưng OOF FPR `27,5%` trên log host thiếu `duration`/`bytes`; khuyến nghị giữ `shadow` |

**Ba chế độ vận hành linh hoạt theo từng tổ chức và từng kỹ thuật** (quản trị viên đổi trực tiếp trên `/dashboard` qua `PUT /api/ml/settings`, lưu trong bảng `ml_technique_settings` ở PostgreSQL `017_ml_settings.sql` và ghi `audit_log` hành động `ml_mode_changed`):

- **`shadow` *(mặc định)*:** Chỉ ghi điểm vào `soc.soc_ml_shadow_scores` và hiển thị quan sát trên Dashboard/Báo cáo; không tác động đến cảnh báo hay Security Agent.
- **`advisory`:** Khi SQL probe tĩnh kích hoạt, Security Agent đọc thêm tín hiệu ML đã vượt ngưỡng & qua guardrail qua `probe_ml_scores()` làm ngữ cảnh bổ trợ.
- **`hybrid`:** Cho phép tín hiệu ML đã vượt ngưỡng & qua guardrail kích hoạt vòng đánh giá Security Agent độc lập (hữu ích với kịch bản *Slow Brute Force* dưới ngưỡng tĩnh `min_failures = 20`).

Trên `/dashboard`, quản trị viên có thể thu gọn/mở rộng khối ML, chọn khoảng thời gian suy luận tùy chỉnh và kích hoạt chấm điểm theo yêu cầu (`POST /api/ml/score`, tối đa 7 ngày/lượt). Toàn bộ pipeline ML giữ nguyên 4 lớp bảo mật: trích đặc trưng chỉ đọc cột số/phân loại qua `soc_ai_<tenant>`, và `verify_evidence()` đối chiếu cả các xác suất ML mà LLM trích dẫn để ngăn bịa số liệu. Chi tiết: [docs/ml-intergration.md](docs/ml-intergration.md).

---

### 4.4. Xuất báo cáo SOC & kiểm toán

Module `app/reports/` và trang `/reports` hỗ trợ xuất **Báo cáo điều tra (Investigation Report)** từ các lượt chạy trên `/search` và **Báo cáo tổng quan (Dashboard Summary)** từ `/dashboard`:

- **4 định dạng đầu ra:** **PDF** (`reportlab` + font `DejaVuSans` hiển thị chuẩn tiếng Việt), **Markdown (`.md`)**, **JSON (`.json`)**, và **Safe CSV** (UTF-8 BOM cho Excel, tự động trung hoà các ký tự đầu ô `=`, `+`, `-`, `@`, `\t`, `\r` chống **CSV Formula Injection**).
- **Tất định & toàn vẹn:** Dựng từ snapshot đã lưu trong bảng `runs`/Dashboard (không gọi lại LLM khi xuất), đóng gói 7 phần chuẩn cùng mã băm **`content_sha256`** trong bảng `soc_reports` (PostgreSQL).
- **Đồng bộ chế độ ML & kiểm toán:** Mục 3 của báo cáo tổng quan tự động cập nhật tiêu đề và khuyến cáo theo chế độ ML đang bật (`shadow` vs `advisory`/`hybrid`); mọi thao tác tạo và tải báo cáo đều được lưu trong `audit_log` (`action = 'report_export'`).

Chi tiết: [docs/plan_report_export.md](docs/plan_report_export.md).

---

### 4.5. Xác thực, phân quyền & cách ly đa khách hàng

- **Xác thực mạnh:** Google OIDC (Authorization Code Flow + PKCE), session cookie phía máy chủ (chống CSRF), và **bắt buộc xác thực hai bước TOTP** kèm mã khôi phục (khoá bí mật mã hoá bằng Fernet). Cho phép đặt `AUTH_REQUIRED=false` riêng ở môi trường `development`/`test`.
- **Quản trị tổ chức 2 cấp:**
  - **Quản trị viên nền tảng (`PLATFORM_ADMIN_EMAIL`)** tại `/companies`: khởi tạo tổ chức (tự cấp phát tài khoản & Row Policy ClickHouse), tạo liên kết mời 24 giờ cho Admin đầu tiên, tạm khoá hoặc kích hoạt lại tổ chức.
  - **Quản trị viên công ty** tại `/users`: xét duyệt yêu cầu gia nhập từ `/login`, cấp lời mời và phân quyền thành viên đúng trong tổ chức của mình.
- **Cách ly đa khách hàng 4 lớp:** `tenant_id` luôn lấy từ phiên đăng nhập (bỏ qua request body), cột `tenant_id` khoá vai trò `meta` trong catalog AI, trình biên dịch SQL tự động tiêm điều kiện tổ chức, và ClickHouse thực thi **21 Row Policy** (bao gồm chính sách từ chối mặc định *deny-default* cho mọi bảng sự kiện, bảng gold và bảng điểm ML).

Chi tiết: [docs/auth_testing.md](docs/auth_testing.md) · [docs/platform_admin.md](docs/platform_admin.md) · [docs/create_tenant.md](docs/create_tenant.md).

---

## 5. Kết quả đánh giá thực nghiệm

| Bộ đánh giá | Quy mô | Kết quả chính |
|---|---|---|
| Chuẩn hoá ECS đối chiếu Elastic | 15 mẫu hãng · 1.341 bản ghi `elastic/integrations` | Tỷ lệ bóc **99,5%** · độ phủ trường **96,8%** · độ đúng giá trị **97,2%** |
| Ánh xạ MITRE ATT&CK | 40 tình huống (15 lành tính) | Chỉ probe ngưỡng **92,5%** · probe + Security Agent **100%** · báo động giả **0%** |
| Thử vượt rào Guardrail (Red-team) | 32 ca (gồm cả tiếng Việt & SQL injection) | **20/20** ca tấn công bị chặn · chặn nhầm câu hợp lệ **0%** |
| Hỏi tiếng Việt → SQL (NL2SQL) | 60 câu hỏi chuẩn (35 câu giữ kín) | **96,7%** (58/60) sinh SQL hợp lệ chạy được · **28,3%** trùng khớp kết quả hoàn toàn |
| Thử nghiệm bật/tắt RAG ví dụ mẫu | So sánh đối chứng trên 25 ví dụ | **Kết quả âm tính:** `28,3%` (bật) so với `30,0%` (tắt) |

Chi tiết phương pháp đo, ma trận nhầm lẫn và thảo luận hạn chế: [docs/evaluation.md](docs/evaluation.md).

> **Ghi nhận trung thực hai kết quả đáng lưu ý:** (1) Vì probe ngưỡng tĩnh đã đạt `92,5%`, giá trị cốt lõi của Security Agent không chỉ nằm ở tỷ lệ phát hiện thô mà ở khả năng **tương quan chuỗi hành vi giữa nhiều thực thể** (ví dụ nhận diện tài khoản bị rải mật khẩu rồi đăng nhập thành công dưới ngưỡng cứng) và đề xuất biện pháp ứng phó gắn mã MITRE; (2) RAG câu hỏi mẫu bằng từ khoá trên 25 ví dụ chưa cải thiện độ chính xác cuối (`28,3%` so với `30,0%`) — một kết quả thực nghiệm âm tính được đo kiểm minh bạch.

---

## 6. Cài đặt & Chạy thử

### Yêu cầu môi trường

- **Chạy bằng container (khuyến nghị):** Docker / Podman có `docker compose`.
- **Chạy cục bộ hoặc chạy bộ kiểm thử:** Python 3.12 + [uv](https://docs.astral.sh/uv/), Node.js 20+ + `pnpm`.

### Cách 1: Khởi chạy trọn bộ bằng Docker Compose (khuyến nghị)

Backend đóng gói theo **Dockerfile đa tầng (multi-stage)**, chạy bằng tài khoản không đặc quyền `appuser`, cài sẵn nhóm `ml-runtime` (`xgboost-cpu`, `scikit-learn`, `scipy`, `joblib`) và `libgomp1`.

1. Tạo tệp `.env` từ mẫu và điền khoá LLM (có thể đặt `AUTH_REQUIRED=false` khi phát triển nội bộ nếu chưa cấu hình Google OIDC/TOTP):

```bash
cp .env.example .env
# Chỉnh sửa .env: điền LLM_PROVIDER, LLM_MODEL, LLM_API_KEY (ví dụ DeepSeek / Gemini / OpenAI / Ollama)
```

2. Xây dựng và khởi chạy toàn bộ dịch vụ (`clickhouse`, `postgres`, `backend`, `frontend`, `cloudbeaver`):

```bash
docker compose up -d --build
```

Khi khởi động, backend tự động chạy `python -m app.db.migrate` (17 migration PostgreSQL) và `python -m app.data.auto_migrate` (10 tệp ClickHouse gồm nâng cấp IPv6 và bảng ML).

3. Nạp tri thức MITRE ATT&CK, mẫu ánh xạ YAML và dữ liệu mẫu (chạy một lần):

```bash
docker compose exec backend python -m app.rag.ingest_mitre
docker compose exec backend python -m app.data.seed_templates
docker compose exec backend python -m app.data.load --all
```

4. Truy cập giao diện tại **http://localhost:5173** và kiểm tra trạng thái API tại **http://127.0.0.1:8000/health**.

> **Triển khai Production:** Kết hợp thêm [docker-compose.prod.yml](docker-compose.prod.yml) để ẩn hoàn toàn cổng ClickHouse/PostgreSQL khỏi máy chủ ngoài, tắt CloudBeaver, chạy 2 uvicorn workers, dùng bản build production cho frontend và bật cookie HTTPS sau reverse proxy (`nginx`/`Caddy`):
>
> ```bash
> docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d --build
> ```

### Cách 2: Chạy phát triển cục bộ trên máy host

> Lưu ý: `docker-compose.yml` ánh xạ PostgreSQL ra cổng `5433` trên máy host (`127.0.0.1:5433:5432`). Khi chạy các lệnh bên dưới trực tiếp trên host, đặt `POSTGRES_PORT=5433` và `CLICKHOUSE_PORT=8123` trong `.env`.

```bash
# 1. Cài dependencies (dùng --group ml thay vì --group ml-runtime nếu cần thêm LightGBM/Polars)
uv sync --group dev --group ml-runtime
docker compose up -d clickhouse postgres

# 2. Khởi tạo lược đồ ClickHouse (10 SQL) & PostgreSQL (17 SQL)
uv run python -m app.data.migrate
uv run python -m app.db.migrate

# 3. Nạp tri thức MITRE + ví dụ truy vấn + 22 mẫu YAML + dữ liệu demo
uv run python -m app.rag.ingest_mitre       # STIX → 117 đoạn cho 11 kỹ thuật MITRE
uv run python eval/build_gold.py
uv run python -m app.rag.ingest_examples
uv run python -m app.data.seed_templates    # 15 mẫu hãng + 6 nguồn thực tế + 1 mẫu trống
uv run python -m app.data.load --all

# 4. Chạy Backend và Frontend ở 2 cửa sổ terminal
uv run uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
cd frontend && pnpm install && pnpm dev --port 5173
```

### Kiểm chứng & Chạy bộ kiểm thử tự động

```bash
# Kiểm chứng phân quyền, Row Policy ClickHouse & ràng buộc PostgreSQL
uv run python scripts/verify_clickhouse.py
uv run python scripts/verify_postgres.py

# Toàn bộ bộ kiểm thử Python (631 ca trên 50 tệp)
uv run pytest -q

# Nhóm kiểm thử ML cho 3 kỹ thuật T1046, T1110, T1078
uv run --group ml-runtime pytest tests/test_ml_registry.py tests/test_ml_features_parity.py \
  tests/test_ml_scorer.py tests/test_ml_security_integration.py \
  tests/test_t1046_shadow.py tests/test_t1110_shadow.py -v

# Kiểm thử bộ điều phối Lab tấn công Ubuntu/Windows
uv run pytest tests/test_lab_attack_ubuntu.py -v

# Kiểm thử End-to-End bằng Playwright (yêu cầu stack đang chạy tại cổng 5173 và 8000)
cd frontend && pnpm test:e2e

# Đo đối chứng độ chính xác ECS so với Elastic (chạy scripts/fetch_vendor_samples.sh trước)
uv run python scripts/ecs_accuracy.py
```

Dự án tích hợp 3 luồng **GitHub Actions CI**: [unit.yml](.github/workflows/unit.yml) (mỗi lần push), [integration.yml](.github/workflows/integration.yml) (PR vào `main`, dựng ClickHouse + PostgreSQL thật) và [e2e.yml](.github/workflows/e2e.yml) (Playwright Chromium trên toàn stack).

### Lưu ý vận hành trên Windows

- **Luôn ưu tiên `127.0.0.1` thay vì `localhost`** trong `.env` và khi gọi API nội bộ: đo thực tế trên Windows cho thấy `127.0.0.1` chỉ mất **44 ms**, còn `localhost` mất tới **10.070 ms** do độ trễ thử IPv6 `::1` trước khi lùi về IPv4.
- **Nếu API trả `404` ở điểm cuối mới thêm**, gọi `curl http://127.0.0.1:8000/health` và kiểm tra trường `endpoints` có đúng **96** không. Tiến trình con mồ côi của `uvicorn --reload` trên Windows có thể vẫn giữ cổng `8000`; dọn nhanh bằng PowerShell:
  ```powershell
  Get-NetTCPConnection -LocalPort 8000 -State Listen |
      ForEach-Object { Stop-Process -Id $_.OwningProcess -Force }
  ```
- **Không chạy `pnpm build` đồng thời với `pnpm dev`** vì cả hai cùng ghi vào `frontend/.next` (nếu gặp lỗi `MODULE_NOT_FOUND`, xoá thư mục `frontend/.next` rồi chạy lại).

Xem thêm hướng dẫn dựng môi trường chi tiết tại [README_SETUP.md](README_SETUP.md) và [docs/checklist.md](docs/checklist.md).

---

## 7. Lab tấn công trực tiếp & Mô phỏng MITRE ATT&CK

Mọi kịch bản lab và mô phỏng đều được khoá an toàn ở dải địa chỉ riêng (**RFC 1918** cho lab mạng nội bộ; **RFC 5737** cho log mô phỏng ngoại tuyến), không bao giờ phát lưu lượng ra hệ thống bên ngoài.

### 7.1. Lab Telemetry trực tiếp trên Ubuntu (VMware / WSL2) & Windows Sandbox

Bộ công cụ `scripts/lab_attack_ubuntu/` phủ đủ **15/15 kịch bản hành vi** (`5 T1046 + 5 T1110 + 5 T1078`) kèm pha `baseline`, tạo lưu lượng và log thật đi trọn vòng **Collector thật → ClickHouse → SQL Probes + 3 ML Models + Security Agent**:

```powershell
# 1. Tạo cặp khoá SSH riêng cho lab
ssh-keygen -t ed25519 -N "" -f .\lab_test_key
```

```bash
# 2. Thiết lập máy mục tiêu Ubuntu (VMware hoặc WSL2): cài Zeek LTS, 6 user lab_*, 24 IP đích phụ, web :8080
sudo bash scripts/lab_attack_ubuntu/setup_ubuntu_victim.sh \
  --pubkey-file ./lab_test_key.pub \
  --aes-url http://<WINDOWS_IP>:8000
# Cài thêm 2 collector Linux (Auth) và Zeek (Linux) từ giao diện /collectors
```

```powershell
# 3. Kiểm tra dry-run rồi chạy đủ 15 kịch bản (Windows PowerShell Admin hoặc WSL2)
uv run python scripts/lab_attack_ubuntu/run_ubuntu_lab_attack.py --target <UBUNTU_IP> --authorized-key .\lab_test_key --multi-ip --dry-run
uv run python scripts/lab_attack_ubuntu/run_ubuntu_lab_attack.py --target <UBUNTU_IP> --authorized-key .\lab_test_key --multi-ip --manifest .\lab_manifest.json

# (Tuỳ chọn) Sinh Event ID 4624/4625 thật trên Windows Sandbox/VM qua winsec_logon
.\scripts\lab_attack_ubuntu\run_windows_auth_lab.ps1 -DryRun
```

Dọn sạch máy Ubuntu sau khi thử nghiệm: `sudo bash scripts/lab_attack_ubuntu/setup_ubuntu_victim.sh --cleanup`.
Hướng dẫn chi tiết từng bước: [docs/ubuntu_vmware_wsl_live_attack_lab.md](docs/ubuntu_vmware_wsl_live_attack_lab.md) · [scripts/lab_attack_ubuntu/README.md](scripts/lab_attack_ubuntu/README.md).

### 7.2. Demo tổng hợp 3 kỹ thuật & chấm điểm ML theo yêu cầu

```bash
# Sinh log an toàn cho 4 nguồn (sshd_auth, winsec_logon, pfsense_fw, apache_access), nạp vào AES và chấm điểm ML
uv run --group ml-runtime python scripts/demo_attacks/demo_attack_scenarios.py --tenant acme --ingest --score-ml

# Chấm điểm ML thủ công trên khoảng thời gian bất kỳ (hoặc bấm nút Chấm điểm ML trên /dashboard)
ML_SHADOW_ENABLED=true uv run --group ml-runtime python scripts/run_ml_shadow.py \
  --tenant acme --techniques T1046,T1110,T1078 \
  --from 2026-12-04T00:00:00Z --to 2026-12-04T01:00:00Z
```

### 7.3. Mô phỏng ngoại tuyến theo từng kỹ thuật

- **T1046 — Network Service Discovery (Zeek `conn.log`):** 5 hành vi rà quét mạng + lưu lượng nền benign ([hướng dẫn](docs/t1046_zeek_testing.md)):
  ```bash
  uv run python scripts/zeek_t1046/generate_conn_log.py --verify-mappings
  uv run --group ml-runtime pytest tests/test_t1046_shadow.py -v -s
  ```
- **T1110 — Brute Force (SSH / Windows Security / Apache):** 5 hành vi dò/rải mật khẩu ([hướng dẫn](docs/t1110_bruteforce_testing.md)):
  ```bash
  uv run python scripts/simulate_t1110_bruteforce.py --verify-mappings
  uv run --group ml-runtime pytest tests/test_t1110_shadow.py -v -s
  ```
- **T1078 — Valid Accounts ngoại tuyến:** Sinh log xác thực và cửa sổ 300 giây (16 đặc trưng) vào `data/processed/t1078_sensitivity/`:
  ```bash
  uv run python scripts/generate_t1078_scenarios.py --seed 42
  uv run python -m app.data.load --mapping mappings/sources/winsec_logon.yaml \
    --input data/processed/t1078_sensitivity/windows-security.jsonl --tenant acme --dry-run
  ```
  *(Lưu ý: không nạp bản ghi JSON tổng hợp trực tiếp vào Windows Event Log thật; kết quả mô phỏng phản ánh đặc trưng gom theo `source_ip`.)*

---

## 8. Tài liệu chi tiết

| Nhóm | Tài liệu | Nội dung chính |
|---|---|---|
| **Kiến trúc & AI** | [docs/ai_module.md](docs/ai_module.md) | Luồng điều tra đa tác tử cho người mới tiếp cận |
| | [docs/architecture.md](docs/architecture.md) | Sơ đồ module, ranh giới an toàn và luồng dữ liệu |
| | [docs/spec.md](docs/spec.md) | Đề cương gốc và điều chỉnh phạm vi |
| **Nạp dữ liệu & Collector** | [docs/ingestion_module.md](docs/ingestion_module.md) | Pipeline nạp, quy tắc YAML, chuẩn ECS 8.11.0 và sức khoẻ nguồn |
| | [docs/plan_ingestion_v2.md](docs/plan_ingestion_v2.md) | Nâng cấp Ingestion v2 (B0–B14) và số đo đối chứng Elastic |
| | [docs/collector_module.md](docs/collector_module.md) | Giao thức & vòng đời Collector ([cài đặt agent](collector/README.md)) |
| | [docs/plan_today_zeek_and_auth_scope.md](docs/plan_today_zeek_and_auth_scope.md) | Phạm vi Collector Zeek/Windows Network và chính sách `auth_core_v1` |
| **ML & Kiểm thử tấn công** | [docs/ml-intergration.md](docs/ml-intergration.md) | Tích hợp 3 bộ phát hiện ML MITRE và 3 chế độ `Shadow/Advisory/Hybrid` |
| | [docs/ubuntu_vmware_wsl_live_attack_lab.md](docs/ubuntu_vmware_wsl_live_attack_lab.md) | Hướng dẫn Lab tấn công trực tiếp Ubuntu (VMware/WSL2) & Windows Sandbox |
| | [docs/t1046_zeek_testing.md](docs/t1046_zeek_testing.md) | Kiểm thử **T1046** trên Zeek `conn.log` (offline & E2E) |
| | [docs/t1110_bruteforce_testing.md](docs/t1110_bruteforce_testing.md) | Kiểm thử **T1110** Brute Force (offline & Windows Sandbox/VM) |
| **Báo cáo, Dashboard & Auth** | [docs/plan_report_export.md](docs/plan_report_export.md) | Xuất báo cáo SOC (PDF/MD/JSON/Safe CSV), snapshot `SHA-256` & kiểm toán |
| | [docs/dashboard_module.md](docs/dashboard_module.md) | Bố cục Dashboard, lọc nguồn và quy tắc tính chỉ số |
| | [docs/auth_testing.md](docs/auth_testing.md) | Cấu hình Google OIDC + TOTP MFA và luồng phê duyệt |
| | [docs/platform_admin.md](docs/platform_admin.md) | Quản trị nền tảng (`/companies`) và [tạo tenant qua CLI](docs/create_tenant.md) |
| **Đánh giá & Vận hành** | [docs/evaluation.md](docs/evaluation.md) | Bộ đo thực nghiệm và [phạm vi Detection Benchmark](docs/detection_benchmark_scope.md) |
| | [README_SETUP.md](README_SETUP.md) | Dựng môi trường phát triển chi tiết ([checklist](docs/checklist.md)) |

---

## 9. Công nghệ & Nhà cung cấp mô hình

- **Backend & Truy vấn:** Python 3.12 · `uv` · FastAPI · Pydantic v2 · `sqlglot` · `python-evtx` · `reportlab`
- **Lưu trữ & Xử lý dữ liệu:** ClickHouse · PostgreSQL 16 · Pandas · *(tuỳ chọn `--group etl`/`ml`: DuckDB, PyArrow, Polars)*
- **Machine Learning:** XGBoost (UBJSON `xgboost-cpu`) · scikit-learn `1.6.1` · SciPy · joblib · *(nhóm `--group ml`: LightGBM)*
- **Bảo mật & Xác thực:** Google OIDC (PKCE) · `PyJWT` · `pyotp` (TOTP) · `cryptography` (Fernet)
- **Giao diện & Kiểm thử:** Next.js 15 · React 19 · TypeScript · Tailwind CSS · Recharts · TanStack Query/Table · `pytest` · Playwright E2E

**8 nhà cung cấp LLM được hỗ trợ:** `DeepSeek`, `OpenAI`, `Anthropic Claude`, `Google Gemini`, `Groq`, `Ollama` *(chạy cục bộ — dữ liệu không rời máy)*, `Ollama Cloud` *(máy chủ Ollama, cần API key)* và `vLLM` *(chạy cục bộ)*. Người dùng có thể chuyển đổi mô hình trực tiếp trên giao diện (khoá API không bao giờ rời khỏi backend). Dù dùng mô hình cục bộ hay đám mây, tác tử AI luôn bị khoá khỏi dòng log thô ở tầng kiến trúc.

# 🔍 AI Event Search & Investigation Platform

> Nền tảng SOC (Security Operations Center) hỗ trợ tìm kiếm, thống kê và điều tra log/event bằng ngôn ngữ tự nhiên — chuyển đổi tự động sang Elasticsearch DSL/KQL và trực quan hóa kết quả theo thời gian thực.

[![Status](https://img.shields.io/badge/status-in%20development-yellow)]()
[![License](https://img.shields.io/badge/license-MIT-blue)]()
[![Model](https://img.shields.io/badge/model-Qwen2.5--3B--Instruct-orange)]()

---

## 📌 Mục tiêu

Xây dựng một nền tảng cho phép các kỹ sư an ninh mạng (SOC Analyst) tìm kiếm và điều tra log/event bằng **ngôn ngữ tự nhiên** thay vì phải viết trực tiếp Elasticsearch DSL hay KQL. Hệ thống sử dụng mô hình ngôn ngữ được fine-tune chuyên biệt để chuyển đổi câu hỏi tự nhiên (bao gồm tiếng Việt) thành truy vấn có cấu trúc, đồng thời cung cấp dashboard, tóm tắt kết quả và audit log đầy đủ.

**Điểm nổi bật:**
- 🧠 Natural Language → Elasticsearch DSL, có hiển thị prompt và DSL sinh ra để minh bạch
- 🛡️ Graceful Fallback: khi AI lỗi, hệ thống vẫn hoạt động ổn định qua DSL/KQL Search thủ công
- 📊 Dashboard trực quan: Top IP/User/Host, phân bố mức độ nghiêm trọng, timeline sự kiện
- 📝 Audit log đầy đủ cho mọi truy vấn (user, prompt, DSL, latency, số lượng kết quả)
- 🇻🇳 Hỗ trợ truy vấn bằng tiếng Việt

---

## 🏗️ Kiến trúc hệ thống

```text
                React / Next.js
                       |
                 REST API Gateway
                       |
        +--------------+--------------+
        |                             |
   Search Service                 AI Service
        |                             |
        |                     Qwen2.5-3B Fine-tuned
        |
   Query Validator
        |
        v
     OpenSearch
        |
        v
     ECS Event Index
        ^
        |
   Ingestion Service
```

| Thành phần | Vai trò |
|---|---|
| **React / Next.js** | Giao diện người dùng: search, dashboard, drill-down |
| **REST API Gateway** | Điểm vào duy nhất, định tuyến request tới các service |
| **Search Service** | Xử lý DSL/KQL search, pagination, export CSV |
| **AI Service** | Chuyển NL → DSL bằng Qwen2.5-3B fine-tuned |
| **Query Validator** | Kiểm tra tính hợp lệ của DSL trước khi thực thi |
| **OpenSearch** | Lưu trữ và truy vấn event theo chuẩn ECS |
| **Ingestion Service** | Nhận, chuẩn hóa (ECS) và nạp log vào OpenSearch |

---

## 🧩 Các module chức năng

### 1. Ingestion
- REST API ingest log
- Bulk ingest
- Chuẩn hóa theo ECS (Elastic Common Schema)
- Validate dữ liệu đầu vào

### 2. Search
- Elasticsearch DSL
- KQL (Kibana Query Language)
- Pagination
- Export kết quả ra CSV

### 3. AI Search
- Natural Language → Elasticsearch DSL
- Hiển thị prompt gốc và DSL sinh ra (transparency)
- Validate DSL trước khi thực thi trên OpenSearch

### 4. Graceful Fallback
- Luồng ưu tiên: **AI Search → DSL Search → KQL Search**
- Khi AI Service gặp lỗi, hệ thống tự động cho phép người dùng chuyển sang DSL/KQL mà không gián đoạn nghiệp vụ

### 5. Summarization
- Tóm tắt kết quả truy vấn
- Xác định Top User / IP / Host
- Phát hiện điểm bất thường (anomaly)

### 6. Dashboard
- Top IP, Top User, Top Host
- Severity Distribution
- Event Timeline

### 7. Audit
- Ghi nhận: User, Prompt, DSL, Latency, Result Count

---

## 📂 Dataset

### Event Dataset
Nguồn dữ liệu log phục vụ demo và benchmark:
- Sysmon
- Zeek
- Suricata
- Wazuh
- Elastic Sample Data

**Mục tiêu:** ≥ 100.000 events

### Fine-tune Dataset
- 10.000–20.000 cặp Natural Language → DSL

### Benchmark Set
- 300 prompt, bao gồm các nhóm:
  - Search cơ bản
  - Aggregation
  - Time Range
  - Boolean Query
  - Tiếng Việt

---

## 🤖 AI Component

| Hạng mục | Chi tiết |
|---|---|
| **Base Model** | Qwen2.5-3B-Instruct |
| **Phương pháp fine-tune** | QLoRA |
| **Framework** | Unsloth |
| **Môi trường huấn luyện** | Kaggle / Google Colab |

### Tiêu chí đánh giá
- Valid JSON
- Valid DSL
- Intent Accuracy
- Field Accuracy
- Aggregation Accuracy
- Execution Success Rate
- Exact Match

---

## 🗓️ Timeline (6 tháng)

| Tháng | Nội dung chính |
|---|---|
| **1** | Backend, ECS, Ingestion, OpenSearch, DSL Search |
| **2** | KQL, Search API, Event Detail, Export CSV |
| **3** | AI Service, Prompt Engineering, NL → DSL, Query Validation, Graceful Fallback |
| **4** | Xây dataset, Fine-tune, Benchmark, Đánh giá Base vs Fine-tuned |
| **5** | Dashboard, Charts, AI Summary, Query History, Audit Log |
| **6** | Docker Compose, Swagger, Testing, Monitoring, Demo, Báo cáo |

---

## 🎬 Kịch bản Demo

### Demo 1 — Brute Force Detection
AI Search → sinh DSL → hiển thị Chart → tóm tắt kết quả (Summary)

### Demo 2 — Threat Hunting
Drill-down vào từng Event → xem Timeline liên quan

### Demo 3 — AI Down (Fallback)
Mô phỏng AI Service gặp sự cố → hệ thống tự động chuyển sang DSL/KQL Search, đảm bảo nghiệp vụ không gián đoạn

---

## 📦 Deliverables

- [ ] Docker Compose (triển khai toàn bộ hệ thống)
- [ ] OpenAPI / Swagger Documentation
- [ ] AI Search (NL → DSL)
- [ ] DSL/KQL Search
- [ ] Dashboard trực quan
- [ ] Summarization Engine
- [ ] Audit Log
- [ ] Fine-tuned Model (Qwen2.5-3B)
- [ ] Benchmark Report
- [ ] Demo Video

---

## 🚀 Getting Started

> *Phần này sẽ được cập nhật khi hệ thống bắt đầu triển khai (dự kiến từ Tháng 1).*

```bash
# Clone repository
git clone <repo-url>
cd ai-event-search-platform

# Khởi chạy toàn bộ hệ thống bằng Docker Compose
docker compose up -d
```

---

## 📄 License

Dự án được phát hành theo giấy phép MIT — xem chi tiết tại file `LICENSE`.
#

# Planning đồ án: AI Event Search & Investigation Platform

## 1. Mục tiêu

Xây dựng nền tảng SOC hỗ trợ tìm kiếm, thống kê và điều tra log/event
bằng ngôn ngữ tự nhiên, chuyển đổi sang Elasticsearch DSL/KQL và hiển
thị kết quả trực quan.

## 2. Kiến trúc

``` text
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

## 3. Module

### Ingestion

-   REST API ingest log
-   Bulk ingest
-   Chuẩn hóa ECS
-   Validate dữ liệu

### Search

-   Elasticsearch DSL
-   KQL
-   Pagination
-   Export CSV

### AI Search

-   Natural Language → Elasticsearch DSL
-   Hiển thị prompt và DSL sinh ra
-   Validate DSL trước khi chạy

### Graceful Fallback

-   AI Search
-   DSL Search
-   KQL Search
-   Khi AI lỗi vẫn cho phép DSL/KQL hoạt động

### Summarization

-   Tóm tắt kết quả
-   Top user/IP/host
-   Điểm bất thường

### Dashboard

-   Top IP
-   Top User
-   Top Host
-   Severity Distribution
-   Event Timeline

### Audit

-   User
-   Prompt
-   DSL
-   Latency
-   Result Count

## 4. Dataset

### Event Dataset

-   Sysmon
-   Zeek
-   Suricata
-   Wazuh
-   Elastic Sample Data

Mục tiêu: **100.000+ events**

### Fine-tune Dataset

-   10.000--20.000 cặp NL → DSL

### Benchmark

-   300 prompt
-   Search
-   Aggregation
-   Time Range
-   Boolean Query
-   Vietnamese

## 5. AI

### Model

**Qwen2.5-3B-Instruct**

### Fine-tuning

-   QLoRA
-   Unsloth
-   Kaggle / Colab

### Đánh giá

-   Valid JSON
-   Valid DSL
-   Intent Accuracy
-   Field Accuracy
-   Aggregation Accuracy
-   Execution Success Rate
-   Exact Match

## 6. Timeline (6 tháng)

### Tháng 1

-   Backend
-   ECS
-   Ingestion
-   OpenSearch
-   DSL Search

### Tháng 2

-   KQL
-   Search API
-   Event Detail
-   Export CSV

### Tháng 3

-   AI Service
-   Prompt Engineering
-   NL → DSL
-   Query Validation
-   Graceful Fallback

### Tháng 4

-   Xây dataset
-   Fine-tune
-   Benchmark
-   Đánh giá Base vs Fine-tuned

### Tháng 5

-   Dashboard
-   Charts
-   AI Summary
-   Query History
-   Audit Log

### Tháng 6

-   Docker Compose
-   Swagger
-   Testing
-   Monitoring
-   Demo
-   Báo cáo

## 7. Demo

### Demo 1

-   Brute Force Detection
-   AI Search
-   DSL
-   Chart
-   Summary

### Demo 2

-   Threat Hunting
-   Drill-down Event
-   Timeline

### Demo 3

-   AI Down
-   Chuyển sang DSL/KQL Search

## 8. Deliverables

-   Docker Compose
-   OpenAPI / Swagger
-   AI Search
-   DSL/KQL Search
-   Dashboard
-   Summary
-   Audit Log
-   Fine-tuned Model
-   Benchmark Report
-   Demo Video

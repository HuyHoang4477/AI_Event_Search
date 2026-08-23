# Canonical Schema

soc_unified_events — Unified Security Event Schema

1. Time & Event Identity

| Field            | ClickHouse Type          | Mô tả                  | Ví dụ                                  |
| ---------------- | ------------------------ | ---------------------- | -------------------------------------- |
| `timestamp`      | `DateTime64(3)`          | Thời điểm event xảy ra | `2026-08-23 10:25:31.123`              |
| `event_id`       | `String`                 | ID duy nhất của event  | `evt-00123`                            |
| `event_kind`     | `LowCardinality(String)` | Loại record/event      | `event`, `alert`, `signal`             |
| `event_category` | `LowCardinality(String)` | Nhóm chính của event   | `network`, `process`, `authentication` |
| `event_outcome`  | `LowCardinality(String)` | Kết quả của hành động  | `success`, `failure`, `blocked`        |

2. Observer / Log Source

| Field              | ClickHouse Type          | Mô tả                           | Ví dụ                             |
| ------------------ | ------------------------ | ------------------------------- | --------------------------------- |
| `observer_vendor`  | `LowCardinality(String)` | Nhà cung cấp hệ thống tạo event | `Microsoft`, `Cisco`              |
| `observer_product` | `LowCardinality(String)` | Sản phẩm tạo event              | `Sysmon`, `Zeek`, `Suricata`      |
| `observer_type`    | `LowCardinality(String)` | Loại hệ thống quan sát          | `endpoint`, `network`, `firewall` |

3. Network

| Field               | ClickHouse Type          | Mô tả                    | Ví dụ                 |
| ------------------- | ------------------------ | ------------------------ | --------------------- |
| `source_ip`         | `IPv4`                   | Địa chỉ IP nguồn         | `10.10.20.15`         |
| `destination_ip`    | `IPv4`                   | Địa chỉ IP đích          | `8.8.8.8`             |
| `source_port`       | `UInt16`                 | Port nguồn               | `49152`               |
| `destination_port`  | `UInt16`                 | Port đích                | `443`                 |
| `network_protocol`  | `LowCardinality(String)` | Protocol ở tầng ứng dụng | `HTTP`, `DNS`, `SSH`  |
| `network_transport` | `LowCardinality(String)` | Transport protocol       | `TCP`, `UDP`, `ICMP`  |
| `network_direction` | `LowCardinality(String)` | Hướng kết nối            | `inbound`, `outbound` |

4. Network Traffic

| Field                 | ClickHouse Type | Mô tả                         | Đơn vị  |
| --------------------- | --------------- | ----------------------------- | ------- |
| `network_duration`    | `Float32`       | Thời lượng connection/session | seconds |
| `source_bytes`        | `UInt64`        | Số byte gửi từ source         | bytes   |
| `destination_bytes`   | `UInt64`        | Số byte từ destination        | bytes   |
| `source_packets`      | `UInt32`        | Số packet từ source           | packets |
| `destination_packets` | `UInt32`        | Số packet từ destination      | packets |

5. Host / Process / File

| Field                 | ClickHouse Type          | Mô tả                    | Ví dụ            |
| --------------------- | ------------------------ | ------------------------ | ---------------- |
| `user_name`           | `LowCardinality(String)` | User liên quan đến event | `administrator`  |
| `process_name`        | `String`                 | Tên process              | `powershell.exe` |
| `process_pid`         | `UInt32`                 | Process ID               | `4812`           |
| `process_parent_name` | `String`                 | Parent process           | `explorer.exe`   |
| `file_path`           | `String`                 | Đường dẫn file           | `C:\Temp\a.exe`  |
| `file_hash_md5`       | `String`                 | MD5 của file             | `d41d8cd...`     |
| `file_hash_sha256`    | `String`                 | SHA-256 của file         | `abc123...`      |

6. Web / Application

| Field                       | ClickHouse Type          | Mô tả                | Ví dụ               |
| --------------------------- | ------------------------ | -------------------- | ------------------- |
| `http_method`               | `LowCardinality(String)` | HTTP method          | `GET`, `POST`       |
| `http_response_status_code` | `UInt16`                 | HTTP response status | `200`, `403`, `500` |
| `url_domain`                | `String`                 | Domain được truy cập | `example.com`       |

7. AI / Detection / Enrichment

| Field                    | ClickHouse Type          | Mô tả                                  | Ví dụ                   |
| ------------------------ | ------------------------ | -------------------------------------- | ----------------------- |
| `ai_is_anomaly`          | `UInt8`                  | Event có bị phát hiện là anomaly không | `0`, `1`                |
| `ai_score`               | `Float32`                | Điểm anomaly/risk chuẩn hóa            | `0.92`                  |
| `rule_name`              | `String`                 | Detection rule đã trigger              | `Suspicious PowerShell` |
| `enrich_geo_country_iso` | `LowCardinality(String)` | Quốc gia của IP sau enrichment         | `VN`, `US`              |

8. Raw Event

| Field     | ClickHouse Type | Mô tả                                      | Ví dụ                                          |
| --------- | --------------- | ------------------------------------------ | ---------------------------------------------- |
| `message` | `String`        | Nội dung log/event gốc trước khi normalize | `{"src_ip":"10.10.20.15","dest_port":443,...}` |



# Data Ingestion flow

```mermaid
flowchart TD
    PROJECT["PROJECT<br/>'Enterprise SOC'"]

    DATASOURCE["DATA SOURCE<br/>id | name | type<br/>ingestion_method | schema<br/>status | created_at"]

    FILE["FILE<br/>• CSV<br/>• JSON<br/>• TXT"]
    AGENT["AGENT<br/>• Sysmon<br/>• Linux<br/>• Windows"]
    API["API<br/>• REST API<br/>• Webhook"]

    INGESTION["INGESTION LAYER<br/>Receive | Validate<br/>Buffer | Parse"]

    PARSER["PARSER<br/>LANL | Sysmon<br/>Zeek | Generic"]

    NORMALIZER["NORMALIZER<br/>Source Schema<br/>↓<br/>Canonical Schema"]

    RAWEVENTS[("RAW EVENTS<br/>Original log<br/>schema preserved")]
    CANONICAL[("CANONICAL EVENTS<br/>Common fields")]

    CLICKHOUSE[("CLICKHOUSE")]
    AI_SEARCH["AI EVENT SEARCH"]

    PROJECT -->|1 : N| DATASOURCE

    DATASOURCE --> FILE
    DATASOURCE --> AGENT
    DATASOURCE --> API

    FILE --> INGESTION
    AGENT --> INGESTION
    API --> INGESTION

    INGESTION --> PARSER
    PARSER --> NORMALIZER

    NORMALIZER --> RAWEVENTS
    NORMALIZER --> CANONICAL

    RAWEVENTS --> CLICKHOUSE
    CANONICAL --> CLICKHOUSE

    CLICKHOUSE --> AI_SEARCH
```

## Data Mapping flow

```mermaid
flowchart TD
    CUSTOMER["CUSTOMER"]
    DATASOURCE["Data Source"]
    SOURCESCHEMA["Source Schema"]
    DETECTION["Schema Detection"]

    ENGINE["Mapping Engine"]
    RULES["Rules"]
    AI["AI"]

    PROPOSAL["Mapping Proposal"]
    REVIEW["User Review"]
    SAVED["Saved Mapping"]

    NORMALIZER["Deterministic Normalizer"]

    RAWEVENT[("Raw Event")]
    CANONICAL[("Canonical Event")]

    CLICKHOUSE[("ClickHouse")]
    AI_SEARCH["AI Event Search"]

    CUSTOMER --> DATASOURCE
    DATASOURCE --> SOURCESCHEMA
    SOURCESCHEMA --> DETECTION
    DETECTION --> ENGINE

    ENGINE --> RULES
    ENGINE --> AI

    RULES --> PROPOSAL
    AI --> PROPOSAL

    PROPOSAL --> REVIEW
    REVIEW --> SAVED
    SAVED --> NORMALIZER

    NORMALIZER --> RAWEVENT
    NORMALIZER --> CANONICAL

    RAWEVENT --> CLICKHOUSE
    CANONICAL --> CLICKHOUSE

    CLICKHOUSE --> AI_SEARCH
```

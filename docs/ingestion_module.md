# Canonical Schema

The canonical schema is a standardized representation of log data that allows for consistent analysis and correlation across different

| Field         | Type          | Required | Mô tả                              | Ví dụ                                       |
| ------------- | ------------- | :------: | ---------------------------------- | ------------------------------------------- |
| `event_id`    | UUID/String   |    ✅    | ID duy nhất của event              | `evt-01HXYZ...`                             |
| `event_time`  | DateTime64(3) |    ✅    | Thời điểm event thực sự xảy ra     | `2026-08-20 10:15:32.123`                   |
| `ingested_at` | DateTime64(3) |    ❌    | Thời điểm hệ thống nhận event      | `2026-08-20 10:15:35.421`                   |
| `source`      | String        |    ✅    | Data source sinh ra event          | `zeek`, `sysmon`, `lanl`                    |
| `category`    | String        |    ✅    | Nhóm security event                | `authentication`, `network`, `process`      |
| `event_type`  | String        |    ✅    | Loại event cụ thể                  | `login`, `connection`, `process_creation`   |
| `severity`    | String        |    ❌    | Mức độ nghiêm trọng                | `info`, `low`, `medium`, `high`, `critical` |
| `actor`       | String        |    ❌    | Entity thực hiện hành động         | `alice`, `10.0.0.5`                         |
| `target`      | String        |    ❌    | Entity bị tác động                 | `server-01`, `powershell.exe`               |
| `src_ip`      | IPv6          |    ❌    | Địa chỉ IP nguồn                   | `10.0.0.5`                                  |
| `src_port`    | UInt16        |    ❌    | Port nguồn                         | `52341`                                     |
| `dst_ip`      | IPv6          |    ❌    | Địa chỉ IP đích                    | `8.8.8.8`                                   |
| `dst_port`    | UInt16        |    ❌    | Port đích                          | `443`                                       |
| `action`      | String        |    ❌    | Hành động được thực hiện           | `login`, `connect`, `execute`               |
| `status`      | String        |    ❌    | Kết quả hành động                  | `success`, `failure`, `blocked`             |
| `host`        | String        |    ❌    | Host/server/endpoint liên quan     | `WIN-01`                                    |
| `process`     | String        |    ❌    | Process liên quan                  | `powershell.exe`                            |
| `message`     | String        |    ❌    | Mô tả event dạng text              | `Failed login attempt`                      |
| `attributes`  | JSON          |    ❌    | Các field đặc thù của datasource   | `{"orig_bytes": 5242880}`                   |
| `raw`         | String        |    ❌    | Log nguyên bản trước khi normalize | `...original log...`                        |

### Option 2

| Field              | Ý nghĩa                |
| ------------------ | ---------------------- |
| `event_time`       | Thời điểm xảy ra event |
| `event_id`         | ID event               |
| `event_type`       | Loại event             |
| `event_action`     | Hành động              |
| `event_outcome`    | Kết quả                |
| `user`             | User liên quan         |
| `source`           | Nguồn                  |
| `destination`      | Đích                   |
| `host`             | Máy liên quan          |
| `process`          | Process                |
| `network_protocol` | TCP/UDP/...            |
| `dns_query`        | Domain được query      |
| `severity`         | Mức độ                 |
| `dataset`          | Dataset/source         |
| `raw_event`        | Event gốc              |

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

# Tích hợp Machine Learning (MITRE ATT&CK) vào AI Event Search

> **Trạng thái:** Đã tích hợp hoàn chỉnh 3 bộ phát hiện chuyên biệt từ `notebooks/split/` (`T1046`, `T1110`, `T1078`), **thay thế hoàn toàn** luồng shadow cũ từ `Unified_SOC_ML` (`LightGBM · v2.1.0-shadow`).
> **Registry runtime:** `models/registry/{T1046,T1110,T1078}/<ModelClass>/v1.0.0/`
> **Chế độ mặc định:** `shadow` cho cả 3 kỹ thuật; quản trị viên có thể đổi trực tiếp giữa **Shadow / Advisory / Hybrid** trên Dashboard theo từng tenant mà không cần khởi động lại Docker.

---

## 1. Danh mục Model đã đăng ký (từ `notebooks/split/`)

Tất cả artifact được chuyển đổi một lần bằng [import_split_models.py](../scripts/import_split_models.py), kèm mã băm SHA-256 trong `metadata.json`. Hai model XGBoost được trích tách sang định dạng **`model.ubj` (UBJSON không dùng pickle)** để tương thích tuyệt đối giữa Windows CPU và Docker Linux `python:3.12-slim`.

| Kỹ thuật | Tên MITRE | Model & Registry | Cửa sổ | Số đặc trưng | Ngưỡng | Guardrail bắt buộc | Ghi chú triển khai |
|---|---|---|---:|---:|---:|---|---|
| **T1046** *(Chính)* | Network Service Discovery | `T1046/XGBoost/v1.0.0` (`model.ubj`) | `60s` | 15 | `0.15` | `conn_count >= 5` | F1 0.5180, ROC-AUC 0.9995, FPR 0,0057% |
| **T1046** *(Dự phòng)* | Network Service Discovery | `T1046/RandomForest/v1.0.0` (`model.joblib`) | `60s` | 15 | `0.65` | `conn_count >= 5` | Chuyển đổi qua `ML_T1046_VARIANT=RandomForest` |
| **T1110** | Brute Force | `T1110/XGBoost/v1.0.0` (`model.ubj`) | `300s` | 12 | `0.80` | `failed_auth_count >= 3` | OOF F1 0.9887; guardrail chặn báo nhầm 1 lần gõ sai |
| **T1078** | Valid Accounts | `T1078/RandomForest/v1.0.0` (`model.joblib`) | `300s` | 16 | `0.65` | `success_login_count >= 1` | **Thận trọng:** OOF FPR 27,5% khi chấm log host thiếu duration/bytes; khuyến nghị giữ `shadow` tới khi huấn luyện thêm benign host |

---

## 2. Kiến trúc & Nguyên tắc Bảo mật (Giữ nguyên 4 lớp AES)

1. **AI không thấy log thô:** Các bộ trích xuất đặc trưng trong `app/ml/features/{t1046,t1110,t1078}.py` chỉ đọc cột số và dimension từ `soc.soc_unified_events` qua tài khoản chỉ-đọc `soc_ai_<tenant>`. Không bao giờ đọc `soc.event_raw`, `message` hay `process_command_line`.
2. **Cách ly đa khách hàng:**
   - Điểm ML ghi vào `soc.soc_ml_shadow_scores` (đã mở rộng bởi `database/clickhouse/10_ml_techniques.sql` thêm `technique_id`, `guardrail_passed`, `scoring_mode`, `severity`), tiếp tục hưởng `deny_default_ml_shadow` và Row Policy theo tenant (`app/tenants.py`).
   - Chế độ vận hành từng kỹ thuật lưu bền theo `(tenant_id, technique_id)` trong bảng PostgreSQL `ml_technique_settings` (`database/postgres/017_ml_settings.sql`). Mọi thay đổi đều ghi vào `audit_log` (`action = 'ml_mode_changed'`).
3. **Allowlist + SHA-256:** `app/ml/registry.py` chỉ nạp các đường dẫn cố định trong `TECHNIQUE_ALLOWLIST`, kiểm tra SHA-256, danh sách/thứ tự đặc trưng và `window_seconds` trước khi chạy inference. Không nhận đường dẫn file từ request hay CLI.
4. **Idempotent:** `score_id = sha256(tenant|technique_id|source_system|entity_key|window_start|window_seconds|model_version)` kết hợp `ReplacingMergeTree(scored_at)` và `FINAL` giúp chấm lặp không tạo bản ghi trùng.
5. **Chống LLM bịa xác suất:** Khi bật `advisory` hoặc `hybrid`, `app/detect/probes.py:probe_ml_scores()` trả `AggregateResult(verified=True, provenance="ml_probe")`, và `verify_evidence()` trong `app/agents/security_agent.py` đối chiếu từng giá trị số ML mà LLM trích dẫn.

---

## 3. Ba chế độ vận hành (`Shadow` / `Advisory` / `Hybrid`)

Quản trị viên (`role = admin`) chuyển đổi trực tiếp trên Dashboard (chế độ chung cho cả 3 kỹ thuật hoặc riêng từng thẻ `T1046`, `T1110`, `T1078`) thông qua `PUT /api/ml/settings`:

- **`shadow` (mặc định):** Chỉ chấm điểm và hiển thị trên Dashboard / Báo cáo PDF. Security Agent **không** gọi `probe_ml_scores()`.
- **`advisory`:** Khi ít nhất một SQL probe tĩnh kích hoạt, Security Agent đính kèm thêm tín hiệu ML đã vượt ngưỡng & guardrail vào prompt để tăng ngữ cảnh phân tích.
- **`hybrid`:** Cho phép tín hiệu ML đã vượt guardrail kích hoạt vòng điều tra Security Agent độc lập (ví dụ bắt *Slow Brute Force* dưới ngưỡng tĩnh `min_failures=20`).

---

## 4. API & Vận hành với `docker compose up`

### Khởi chạy bằng Docker Compose

`Dockerfile` đã cài sẵn `libgomp1` + `uv sync --frozen --group ml`, và `docker-compose.yml` mount `./models:/app/models:ro` cùng `ML_SHADOW_ENABLED=true`.

```powershell
docker compose up --build
```

Khi backend khởi động, `app.db.migrate` và `app.data.auto_migrate` tự động áp:
- `database/postgres/017_ml_settings.sql`
- `database/clickhouse/09_ml_shadow.sql` & `10_ml_techniques.sql`

### Kích hoạt chấm điểm (Lựa chọn A)

1. **Trực tiếp trên Dashboard:** Đăng nhập tài khoản `admin` → mục **Phát hiện ML · MITRE ATT&CK** → bấm **"Chấm điểm ML"** (gọi `POST /api/ml/score` trên khoảng thời gian đang xem, tối đa 7 ngày).
2. **Qua CLI:**
   ```powershell
   $env:ML_SHADOW_ENABLED = "true"
   uv run --group ml python scripts/run_ml_shadow.py --tenant acme `
     --from 2026-12-04T00:00:00Z --to 2026-12-04T01:00:00Z `
     --techniques T1046,T1110,T1078
   ```
3. **Qua kịch bản Demo (sinh log + nạp + chấm ML đủ 3 kỹ thuật):**
   ```powershell
   uv run --group ml python scripts/demo_attacks/demo_attack_scenarios.py --tenant acme --ingest --score-ml
   ```

### Danh sách Endpoint `/api/ml/*`

| Method & Path | Quyền | Chức năng |
|---|---|---|
| `GET /api/ml/models` | Thành viên tenant | Xem trạng thái 3 model trong registry, checksum SHA-256 và chế độ hiện tại của tenant |
| `PUT /api/ml/settings` | Chỉ `admin` | Đổi chế độ `shadow` / `advisory` / `hybrid` cho 1 kỹ thuật hoặc `"ALL"` (ghi `audit_log`) |
| `GET /api/ml/scores` | Thành viên tenant | Xem danh sách cửa sổ đã chấm / cảnh báo ML (qua `soc_explorer_<tenant>`) kèm câu hỏi điều tra |
| `POST /api/ml/score` | Chỉ `admin` | Chấm điểm ML theo yêu cầu (tối đa 7 ngày, neo theo `data_max_timestamp`), tự xoá cache Dashboard |

---

## 5. Kiểm thử

```powershell
# Bộ test hồi quy toàn hệ thống
uv run pytest -q

# Bộ test ML cho 3 kỹ thuật từ notebooks/split
uv run --group ml pytest tests/test_ml_registry.py tests/test_ml_features_parity.py tests/test_ml_scorer.py tests/test_ml_security_integration.py -v
```

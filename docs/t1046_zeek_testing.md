# Hướng dẫn kiểm thử Network Service Discovery — Zeek `conn.log` (MITRE ATT&CK T1046) & ML Shadow

Tài liệu này hướng dẫn cách chạy script mô phỏng **T1046 – Network Service Discovery** trên log **Zeek (`conn.log`)** và kiểm thử mô hình ML `XGBoost` (`models/registry/T1046/XGBoost/v1.0.0/model.ubj`, nhập từ `notebooks/split/Network_T1046/T1046-output/models/t1046_xgb_detector_bundle.joblib`) theo cả 2 hướng: **offline (nhanh)** và **End-to-End với Zeek thật trên Linux / WSL2 / VM → Collector → ClickHouse → ML → UI Dashboard**.

---

## 1. Phạm vi hành vi & nguồn log

Script `scripts/zeek_t1046/generate_conn_log.py` mô phỏng an toàn (chỉ dùng IP tài liệu RFC 5737 và dải nội bộ `10.0.0.x`, không gửi traffic mạng thật) **5 đặc trưng hành vi T1046** + lưu lượng nền `benign` trên **Zeek `conn.log`**:

- **5 hành vi T1046:**
  1. `many_ports_single_ip` (`203.0.113.50`): một IP kết nối đến nhiều port khác nhau (Vertical Port Scan — 64 cổng đích trên 1 host trong 60 giây).
  2. `many_hosts_short_time` (`198.51.100.42`): một IP kết nối đến nhiều host trong thời gian ngắn (Horizontal Host Sweep — 28 host đích trên 4 cổng dịch vụ trong ~45 giây).
  3. `failed_connections_burst` (`198.51.100.77`): nhiều kết nối có trạng thái thất bại (90 kết nối liên tiếp gồm `S0`, `REJ`, `RSTO`, `RSTOS0`, tỷ lệ thất bại ≥ 95%, `resp_bytes = 0`).
  4. `connection_volume_spike` (`192.0.2.101`): số lượng kết nối tăng đột biến so với baseline lịch sử của chính IP đó (từ 2–4 kết nối/phút lên 180 kết nối/phút, `conn_count_zscore >> 8`).
  5. `baseline_service_deviation` (`203.0.113.99`): hành vi truy cập dịch vụ khác biệt đáng kể so với baseline (50 phút nền chỉ dùng `{53, 80, 443}` / `{dns, http, ssl}`, sau đó đột ngột thăm dò 26 cổng dịch vụ lạ tách biệt 100%, `new_dst_port_ratio = 1.0`).
- **Đầu ra log Zeek `conn.log`** (`datasets/raw/t1046_sim/`):
  - `zeek_conn.log`: Native Zeek TSV chuẩn `#fields` (`mappings/sources/zeek_conn.yaml` & `collector/zeek.py`)
  - `zeek_conn.jsonl`: Zeek JSONL (`mappings/templates/zeek_json.yaml`)
  - `t1046_ground_truth.jsonl`: nhãn ground-truth từng kết nối
  - `t1046_features_60s.csv`: bảng 15 đặc trưng cửa sổ 60 giây khớp `app/ml/features/t1046.py`

---

## 2. Cách 1 — Test nhanh (Offline: Mapping + Unit Test ML)

### Bước 1: Sinh dữ liệu mô phỏng & kiểm thử ánh xạ YAML
```bash
uv run python scripts/zeek_t1046/generate_conn_log.py --verify-mappings
```
Kết quả kỳ vọng:
- Cả 2 định dạng `zeek_conn.yaml` (qua `ZeekConnSource`) và `zeek_json.yaml` đều đạt `parse_rate=100.0%`, `blocking_errors=0`.
- Kiểm tra 5 đặc trưng hành vi T1046 đạt `Precision=1.0000`, `Recall=1.0000`, `F1=1.0000` (`TP=5`, `FP=0`, `FN=0`).

*(Có thể tăng quy mô dữ liệu bằng `--scale 2.0 --seed 123`.)*

### Bước 2: Chạy unit test kiểm thử model T1046 (`XGBoost · v1.0.0`)
```bash
uv run --group ml pytest tests/test_t1046_shadow.py -v -s
```
Kết quả kỳ vọng: **3/3 PASS**, phát hiện đủ **5/5 IP tấn công** ở ngưỡng `0.15` (`min_events >= 5`) và **0 báo động giả (FP=0)** trên toàn bộ IP nền `10.0.0.x` (kể cả các máy hoạt động 6–10 kết nối/phút vượt guardrail) cũng như các cửa sổ baseline trước tấn công.

*(Có thể chạy thêm bộ kiểm thử generator chi tiết: `uv run pytest tests/test_zeek_t1046_generator.py -v`.)*

---

## 3. Cách 2 — Test End-to-End (Linux / WSL2 / VM + Zeek → Collector → ClickHouse → ML → UI)

> **Lưu ý an toàn:** Chỉ thực hiện kiểm thử trong môi trường lab / VM / WSL2 và chỉ nhắm vào dải tài liệu RFC 5737 (`198.51.100.0/24`, `203.0.113.0/24`) với `IP_TTL=1` hoặc ghi nối tiếp bằng `--append-to`. Không rà quét hệ thống sản xuất hay địa chỉ Internet thật.

### Bước 1: Cài Zeek & Zeek Collector (`zeek_conn`) trong Linux / WSL2 / VM
1. Đảm bảo Zeek đang chạy và tạo file `conn.log` (mặc định `/opt/zeek/logs/current/conn.log`):
   ```bash
   sudo /opt/zeek/bin/zeekctl status
   ```
2. Mở UI **Thu log liên tục** (`/collectors`) → đổi địa chỉ máy chủ từ `http://localhost:8000` sang **IP LAN máy chạy AES** (ví dụ `http://192.168.100.219:8000`).
3. Chọn **`Zeek (Linux)`** (`zeek_conn`), kiểm tra đường dẫn `/opt/zeek/logs/current/conn.log` → bấm **Sao chép lệnh**.
4. Dán lệnh vào terminal trong Linux / WSL2 / VM để cài dịch vụ `aes-collector-zeek`.
   - *(Nếu bị lỗi không kết nối được cổng 8000 tới máy chủ Windows, mở PowerShell Admin trên Windows chạy: `New-NetFirewallRule -DisplayName "AES Backend 8000" -Direction Inbound -Protocol TCP -LocalPort 8000 -Action Allow`.)*

### Bước 2: Tạo sự kiện T1046 trên Zeek `conn.log`
Chọn một trong hai cách dưới đây bên trong máy Linux / WSL2 / VM:

- **Lựa chọn A (Khuyến nghị — đủ cả 5 đặc trưng hành vi + 60 phút baseline, không phát gói mạng):**
  Script tự đọc header `#fields` hiện có của Zeek (kể cả Zeek 9.x có thêm cột `ip_proto`), dịch mốc thời gian về hiện tại UTC và nối vào `conn.log`:
  ```bash
  sudo python3 scripts/zeek_t1046/generate_conn_log.py --append-to /opt/zeek/logs/current/conn.log
  ```

- **Lựa chọn B (Bắt gói thật qua Zeek — Vertical Port Scan an toàn `TTL=1` tới RFC 5737):**
  ```bash
  python3 -c '
  import socket, time
  for p in range(20, 90):
      s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
      s.setsockopt(socket.IPPROTO_IP, socket.IP_TTL, 1)
      s.setblocking(False)
      try:
          s.connect_ex(("203.0.113.50", p))
      except OSError:
          pass
      time.sleep(0.02)
      s.close()
  '
  ```

Chờ 20–30 giây để Zeek flush các kết nối `S0` và `aes-collector-zeek` đẩy log lên ClickHouse (`soc.soc_unified_events`, `source_system = 'zeek_conn'`). Theo dõi nhanh bằng:
```bash
journalctl -u aes-collector-zeek -f
```

### Bước 3: Chạy batch chấm điểm ML Shadow T1046
- **Trên UI (nhanh, tài khoản `admin`):** Mở **Tổng quan (Dashboard)** → khối **`Phát hiện ML · MITRE ATT&CK`** → bấm **`Chấm điểm ML`**.
- **Hoặc qua CLI** (thay `acme` bằng `tenant_id` đang dùng):

  *Linux / WSL:*
  ```bash
  ML_SHADOW_ENABLED=true uv run --group ml python scripts/run_ml_shadow.py \
    --techniques T1046 \
    --tenant acme \
    --source-system zeek_conn \
    --from "$(date -u -d '2 hours ago' +%Y-%m-%dT%H:%M:%SZ)" \
    --to "$(date -u -d '5 minutes' +%Y-%m-%dT%H:%M:%SZ)"
  ```

  *Windows PowerShell:*
  ```powershell
  $env:ML_SHADOW_ENABLED = "true"
  uv run --group ml python scripts/run_ml_shadow.py `
    --techniques T1046 `
    --tenant acme `
    --source-system zeek_conn `
    --from ((Get-Date).ToUniversalTime().AddHours(-2).ToString("yyyy-MM-ddTHH:mm:ssZ")) `
    --to ((Get-Date).ToUniversalTime().AddMinutes(5).ToString("yyyy-MM-ddTHH:mm:ssZ"))
  ```

*(Có thể dùng `--techniques T1046,T1110,T1078` để chạy đồng thời cả 3 bộ phát hiện MITRE.)*

### Bước 4: Xem kết quả trên UI
Mở trang **Tổng quan (Dashboard)** → khối **`Phát hiện ML · MITRE ATT&CK (T1046 · T1110 · T1078)`** → kiểm tra thẻ **`T1046 · Rà quét dịch vụ mạng`** (`XGBoost · v1.0.0 · cửa sổ 60s · conn ≥ 5`):
- Các cửa sổ chứa 5 kịch bản rà quét (`203.0.113.50`, `198.51.100.42`, `198.51.100.77`, `192.0.2.101`, `203.0.113.99`) vượt ngưỡng **`0.15`** và xuất hiện ở mục **`Top IP đáng ngờ`** kèm nút **`Điều tra →`**.
- Các cửa sổ lưu lượng nền bình thường (`10.0.0.x` hoặc `conn_count < 5`) không bị báo động giả.

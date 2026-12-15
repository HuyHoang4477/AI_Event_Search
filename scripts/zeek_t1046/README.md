# Script Mô Phỏng MITRE ATT&CK T1046 — Zeek `conn.log`

Script [generate_conn_log.py](generate_conn_log.py) mô phỏng an toàn (chỉ dùng dải IP tài liệu RFC 5737 và dải nội bộ `10.0.0.x`, không gửi traffic mạng thật) **5 đặc trưng hành vi T1046 (Network Service Discovery)** + lưu lượng nền `benign` trên nguồn log **Zeek (`conn.log`)** để kiểm thử ánh xạ YAML, collector `zeek_conn`, và mô hình ML `T1046/XGBoost/v1.0.0`.

Xem hướng dẫn kiểm thử đầy đủ (Offline + End-to-End Linux/WSL2/VM → Collector → ClickHouse → ML → UI) tại [docs/t1046_zeek_testing.md](../../docs/t1046_zeek_testing.md).

---

## 1. Năm đặc trưng hành vi T1046 được mô phỏng

| Kịch bản | IP mô phỏng | Dấu hiệu hành vi cần phát hiện |
|---|---|---|
| `many_ports_single_ip` | `203.0.113.50` | **Một IP kết nối đến nhiều port khác nhau** (64 cổng đích trên `10.0.0.10` trong 60s) |
| `many_hosts_short_time` | `198.51.100.42` | **Một IP kết nối đến nhiều host trong thời gian ngắn** (28 host nội bộ × 4 cổng trong ~45s) |
| `failed_connections_burst` | `198.51.100.77` | **Nhiều kết nối có trạng thái thất bại** (90 kết nối `S0`/`REJ`/`RSTO`/`RSTOS0`, tỷ lệ lỗi ≥ 95%) |
| `connection_volume_spike` | `192.0.2.101` | **Số lượng kết nối tăng đột biến** (sau 40 phút nền 2–4 kết nối/phút tăng vọt 180 kết nối/phút) |
| `baseline_service_deviation` | `203.0.113.99` | **Hành vi truy cập dịch vụ khác biệt đáng kể so với baseline** (50 phút nền chỉ `{53, 80, 443}`, sau đó thăm dò 26 cổng dịch vụ lạ tách biệt 100%) |
| `benign` | `10.0.0.20–59` | Lưu lượng nền bình thường (gồm cả máy hoạt động 6–10 kết nối `SF`/phút vượt `min_events >= 5` để đo **FP=0**) |

---

## 2. Lệnh chạy nhanh

```bash
# 1. Sinh dữ liệu Zeek conn.log (TSV + JSONL + ground truth + 15 features 60s) & kiểm thử ánh xạ YAML
uv run python scripts/zeek_t1046/generate_conn_log.py --verify-mappings

# Tăng quy mô dữ liệu & đổi seed
uv run python scripts/zeek_t1046/generate_conn_log.py --scale 2.0 --seed 123 --verify-mappings

# 2. Chạy unit test kiểm thử mô hình ML T1046 (XGBoost v1.0.0, ngưỡng 0.15, min_events >= 5)
uv run --group ml pytest tests/test_t1046_shadow.py -v -s

# 3. Chạy bộ test generator đầy đủ (parity 15 features, Zeek 9.x #fields alignment)
uv run pytest tests/test_zeek_t1046_generator.py -v

# 4. Tuỳ chọn E2E trên Linux/WSL2: nối thẳng TSV (tự khớp #fields Zeek 9.x) vào conn.log của aes-collector-zeek
sudo python3 scripts/zeek_t1046/generate_conn_log.py --append-to /opt/zeek/logs/current/conn.log
```

---

## 3. Đầu ra mặc định (`datasets/raw/t1046_sim/`)

- `zeek_conn.log` — Native Zeek TSV chuẩn `#fields` (tương thích 100% `mappings/sources/zeek_conn.yaml` & `collector/zeek.py`)
- `zeek_conn.jsonl` — Zeek JSONL (tương thích 100% `mappings/templates/zeek_json.yaml`)
- `t1046_ground_truth.jsonl` — nhãn ground-truth cho từng dòng kết nối
- `t1046_features_60s.csv` — 15 đặc trưng cửa sổ 60 giây khớp 100% `app/ml/features/t1046.py`

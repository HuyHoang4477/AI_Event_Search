# Hướng dẫn kiểm thử Brute Force (MITRE ATT&CK T1110) & ML Shadow

Tài liệu này hướng dẫn cách chạy script mô phỏng **T1110 – Brute Force** và kiểm thử mô hình ML `XGBoost` (`models/registry/T1110/XGBoost/v1.0.0/model.ubj`, nhập từ `notebooks/split/BruteForce_T1110/T1110-output/models/t1110_detector_bundle.joblib`) theo cả 2 hướng: **offline (nhanh)** và **End-to-End với log thật trên Windows Sandbox / VM → UI Dashboard**.

---

## 1. Phạm vi hành vi & nguồn log

Script `scripts/simulate_t1110_bruteforce.py` mô phỏng an toàn (chỉ dùng IP tài liệu RFC 5737, không gửi traffic mạng thật) **5 đặc trưng hành vi T1110** + lưu lượng nền `benign` trên **3 nguồn log**:

- **5 hành vi T1110:**
  1. `single_ip_many_fails`: nhiều lần đăng nhập thất bại từ cùng một IP (T1110.001).
  2. `single_account_targeted`: một tài khoản nhận nhiều lần thử xác thực từ nhiều IP (Distributed Brute Force).
  3. `password_spraying`: nhiều tài khoản có chuỗi thất bại từ cùng một IP (T1110.003).
  4. `failure_rate_spike`: tần suất đăng nhập thất bại tăng đột biến so với baseline.
  5. `fail_then_success`: đăng nhập thành công ngay sau chuỗi thất bại (T1110 → T1078).
- **3 nguồn log đầu ra** (`datasets/raw/t1110_sim/`):
  - Linux `auth.log` (`sshd_auth.yaml`)
  - Windows Security Event Logs 4624/4625 (`winsec_logon.yaml`)
  - Web Authentication Logs (`apache_access.yaml` & `web_auth.jsonl`)

---

## 2. Cách 1 — Test nhanh (Offline: Mapping + Unit Test ML)

### Bước 1: Sinh dữ liệu mô phỏng & kiểm thử ánh xạ YAML
```bash
uv run python scripts/simulate_t1110_bruteforce.py --verify-mappings
```
Kết quả kỳ vọng: cả 3 nguồn `sshd_auth.yaml`, `winsec_logon.yaml`, `apache_access.yaml` đều đạt `parse_rate=100.0%`, `blocking_errors=0`.

*(Có thể tăng quy mô dữ liệu bằng `--scale 2.0 --seed 123`.)*

### Bước 2: Chạy unit test kiểm thử model T1110 (`XGBoost · v1.0.0`)
```bash
uv run --group ml pytest tests/test_t1110_shadow.py -v -s
```
Kết quả kỳ vọng: **3/3 PASS**, phát hiện đủ các IP tấn công ở ngưỡng `0.80` (`min_failed_attempts >= 3`) và **0 báo động giả (FP=0)** trên IP nền `10.0.0.x`.

---

## 3. Cách 2 — Test End-to-End (Windows Sandbox / VM → Collector → ClickHouse → ML → UI)

> **Lưu ý an toàn:** Không chạy thử đăng nhập sai lên tài khoản Windows Admin/Microsoft chính của máy thật để tránh kích hoạt chính sách khoá tài khoản (Account Lockout). Nên dùng **Windows Sandbox** hoặc **VM**.

### Bước 1: Cài Windows Collector trong Windows Sandbox / VM
1. Mở UI **Thu log liên tục** → đổi địa chỉ máy chủ từ `http://localhost:8000` sang **IP LAN máy chạy AES** (ví dụ `http://192.168.100.219:8000`).
2. Chọn **`Windows (Auth)`** (`winsec_logon`) → bấm **Sao chép lệnh**.
3. Dán lệnh vào PowerShell (Admin) trong Windows Sandbox / VM.
   - *(Nếu bị lỗi không kết nối được cổng 8000, mở PowerShell Admin trên máy chủ Windows thật chạy: `New-NetFirewallRule -DisplayName "AES Backend 8000" -Direction Inbound -Protocol TCP -LocalPort 8000 -Action Allow`.)*

### Bước 2: Tạo sự kiện đăng nhập thất bại thật (Event ID 4625 + 4624) trong Sandbox / VM
Mở PowerShell (Admin) **bên trong Windows Sandbox / VM**:
```powershell
net user lab_t1110 "TestPass@2026!" /add
auditpol /set /subcategory:"Logon" /success:enable /failure:enable

1..20 | ForEach-Object {
    net use "\\127.0.0.1\IPC$" "SaiMatKhau$_" /user:lab_t1110 2>$null
    Start-Sleep -Seconds 2
}
net use "\\127.0.0.1\IPC$" "TestPass@2026!" /user:lab_t1110
net use "\\127.0.0.1\IPC$" /delete /y
```
Chờ 20–30 giây để Collector đẩy log lên ClickHouse (`soc.soc_unified_events`).

### Bước 3: Chạy batch chấm điểm ML Shadow T1110
Trên máy chủ (WSL / Linux), thay `acme` bằng `tenant_id` đang dùng:
```bash
ML_SHADOW_ENABLED=true uv run --group ml python scripts/run_ml_shadow.py \
  --techniques T1110 \
  --tenant acme \
  --from "$(date -u -d '1 hour ago' +%Y-%m-%dT%H:%M:%SZ)" \
  --to "$(date -u -d '5 minutes' +%Y-%m-%dT%H:%M:%SZ)"
```
*(Có thể dùng `--techniques T1046,T1110,T1078` để chạy đồng thời cả 3 kỹ thuật MITRE, hoặc bấm nút **`Chấm điểm ML`** trực tiếp trên Dashboard.)*

### Bước 4: Xem kết quả trên UI
Mở trang **Tổng quan (Dashboard)** → khối **`Phát hiện ML · MITRE ATT&CK (T1046 · T1110 · T1078)`** → kiểm tra thẻ **`T1110 · Dò / rải mật khẩu`** (`XGBoost · v1.0.0 · cửa sổ 300s · fails ≥ 3`):
- Cửa sổ chứa chuỗi 20 lần thất bại sẽ vượt ngưỡng **`0.80`** và xuất hiện ở mục **`Top IP đáng ngờ`**.
- Các cửa sổ bình thường (`failed_auth_count < 3`) không bị báo động giả.

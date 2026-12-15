# Hướng dẫn Kiểm thử Phát hiện Thực tế E2E (Ubuntu VMware · Ubuntu WSL2 · Windows Sandbox) — Đủ 15 Kịch bản T1046 · T1078 · T1110

Tài liệu này hướng dẫn triển khai môi trường lab cô lập phát sinh **lưu lượng mạng thật, xác thực SSH thật, HTTP Web Auth thật và Windows Security Event Log thật** — đi trọn luồng:

**Ubuntu (VMware hoặc WSL2) / Windows Sandbox → AES Collectors (`zeek_conn`, `sshd_auth`, `winsec_logon`) & `/ingest` (`apache_access`) → ClickHouse (`soc_unified_events`, `v_scan_1m`, `v_auth_1m`, `v_session_1m`) → SQL Probes + 3 Mô hình ML (`T1046/XGBoost`, `T1110/XGBoost`, `T1078/RandomForest`) + Security Agent → UI Dashboard**.

> **Rào chắn an toàn (Lab-Only):**
> - Chỉ chấp nhận địa chỉ IPv4 riêng **RFC 1918** (`10.0.0.0/8`, `172.16.0.0/12`, `192.168.0.0/16`); tự động từ chối mọi IP public và tên miền.
> - Tài khoản kiểm thử Ubuntu chỉ gồm 6 user `lab_*` **không có quyền `sudo`**, dùng xác thực **SSH key (`PasswordAuthentication no`, `LogLevel VERBOSE`)** cô lập trong `/etc/ssh/sshd_config.d/99-aes-lab.conf`.
> - Toàn bộ IP phụ/route tạm (`--multi-ip`) và khoá tạm không đăng ký được dọn tự động trong `finally:` (kể cả khi bấm `Ctrl+C`), và máy Ubuntu dọn sạch 100% bằng `--cleanup`.

---

## 1. Ba mô hình triển khai được hỗ trợ

| Mô hình | Máy phát kiểm thử (`run_ubuntu_lab_attack.py`) | Máy mục tiêu cài Collectors & Zeek | Khi nào nên chọn |
|---|---|---|---|
| **A. Windows Host → Ubuntu VMware** *(NAT hoặc Bridged)* | Windows PowerShell (Admin cho `--multi-ip`) | Ubuntu 22.04/24.04 trên VMware (`ens33`) | Giống hạ tầng thật nhất; hỗ trợ cả UFW (`S0`) và cổng đóng (`REJ`). |
| **B. Windows Host → Ubuntu WSL2** | Windows PowerShell (Admin cho `--multi-ip`) | Ubuntu 22.04/24.04 trên WSL2 (`eth0`, `systemd=true`) | Nhẹ, không cần chạy VMware; chạy ngay trên dải `172.16–31.x.x` của `vEthernet (WSL)`. |
| **C. Ubuntu WSL2 → Ubuntu VMware** *(Khuyên dùng cho `--multi-ip`)* | Ubuntu WSL2 (`sudo python3 ... --multi-ip`) | Ubuntu 22.04/24.04 trên VMware (`ens33`) | WSL2 quản lý IP phụ & route tạm bằng `ip addr`/`ip route` Linux rất mượt, không đụng cấu hình card mạng Windows. |

---

## 2. Bảng đối chiếu đủ 15/15 đặc trưng hành vi

### 2.1. T1046 — Network Service Discovery (`zeek conn.log`)

| # | Đặc trưng hành vi | Kịch bản CLI | Lưu lượng thật phát sinh | Tín hiệu Zeek & Phát hiện AES |
|---|---|---|---|---|
| 1 | Một IP kết nối đến nhiều port khác nhau | `t1046_many_ports` | 1 IP kết nối tới **80 cổng TCP** (`13001–13080`) | `unique_dst_port_count = 80` (`REJ`/`S0`) → SQL `T1046` + ML `T1046/XGBoost` (`p ≈ 0.99–1.00`) |
| 2 | Một IP kết nối đến nhiều host trong thời gian ngắn | `t1046_many_hosts` | 1 IP kết nối **24 IP đích phụ** (`10.250.46.10–33`) × 4 cổng = **96 flow** (cần `--multi-ip`) | Zeek ghi đủ **24 `id.resp_h` khác nhau** trong 60s → ML `T1046/XGBoost` |
| 3 | Nhiều kết nối có trạng thái thất bại | `t1046_failed_burst` | **90 kết nối** tới 30 cổng đóng (`10001–10030`) | `failed_conn_ratio = 1.0` (`REJ`/`S0`) → ML `T1046/XGBoost` |
| 4 | Số lượng kết nối tăng đột biến | `t1046_volume_spike` | Sau nền 3 req/phút (`:8080`), bùng nổ **180 kết nối** từ cùng IP chính | `conn_count_zscore` tăng vọt → SQL `T1046` + ML `T1046/XGBoost` |
| 5 | Truy cập dịch vụ khác biệt đáng kể so với baseline | `t1046_baseline_dev` | Sau nền chỉ gọi `:8080`, truy cập **26 cổng chưa từng thấy** (`12001–12026` × 3 = 78 flow) | `new_dst_port_ratio = 1.00` → SQL `T1046` + ML `T1046/XGBoost` |

### 2.2. T1110 — Brute Force (`Linux auth.log` + `Web Auth` + `Windows Security`)

| # | Đặc trưng hành vi | Kịch bản CLI | Sự kiện xác thực thật (SSH + Web `:8080`) | Tín hiệu Log & Phát hiện AES |
|---|---|---|---|---|
| 6 | Nhiều lần đăng nhập thất bại từ cùng một IP | `t1110_single_ip` | 1 IP gửi **25 lần SSH bị từ chối** (`Failed publickey`) + **25 HTTP `401`** vào `lab_victim` | SQL `T1110` (`>= 20`) + ML `T1110/XGBoost` (`>= 0.80`) |
| 7 | Một tài khoản nhận nhiều lần thử xác thực | `t1110_single_account` | **6 IP nguồn** (`--multi-ip`), mỗi IP 4 lỗi vào `lab_target` (= 24 lỗi/tài khoản) | `sshd_auth` & Web log ghi **6 `source_ip`** nhắm 1 tài khoản, mỗi IP ≥ 3 lỗi |
| 8 | Nhiều tài khoản có chuỗi thất bại từ cùng nguồn | `t1110_password_spray` | 1 IP thử trên **12 tài khoản** (4 `lab_*` + 8 `lab_unknown_01..08`, tỷ lệ unknown `66.7%`) | Kích hoạt nhánh **T1110.003** của SQL Probe (`unknown_user >= 50%`) + ML `T1110` |
| 9 | Tần suất đăng nhập thất bại tăng bất thường | `t1110_rate_spike` | **40 lỗi liên tiếp** từ IP chính (SSH + Web `401`/`429`) sau pha nền ít lỗi | `attempt_rate` & `attempt_count_zscore` tăng đột biến → SQL + ML `T1110` |
| 10 | Đăng nhập thành công sau một chuỗi thất bại | `t1110_fail_then_success` | **15 lỗi** rồi ngay lập tức **đăng nhập thành công** (SSH `--authorized-key` + Web `200`) | `failed_then_success_flag = 1` → ML `T1110/XGBoost` (`p ≈ 0.94`) + SQL `T1078` |

### 2.3. T1078 — Valid Accounts (`Linux auth.log` + `zeek_conn` cổng 22 + `Windows Security`)

| # | Đặc trưng hành vi | Kịch bản CLI | Phiên SSH hợp lệ thật (`--authorized-key`) | Tín hiệu Log & Phát hiện AES |
|---|---|---|---|---|
| 11 | Tài khoản quen thuộc đăng nhập từ IP mới | `t1078_new_ip` | `lab_alice` (nền từ IP chính) mở **3 phiên SSH** từ IP phụ mới (`ssh -b`) | `is_first_seen_ip = 1.0`, cùng user xuất hiện từ IP mới |
| 12 | Đăng nhập thành công vào thời gian bất thường | `t1078_off_hours` | `lab_bob` mở **3 phiên SSH** thành công trong khung ngoài giờ (`< 07:00`, `>= 20:00` hoặc cuối tuần theo `ML_TIMEZONE`) | `off_hours_ratio = 1.0` + flow `SF` cổng `22` |
| 13 | Một tài khoản sử dụng từ nhiều nguồn khác nhau | `t1078_many_ips` | `lab_carol` mở phiên SSH thành công từ **5 IP nguồn khác nhau** (`--multi-ip`) | `sshd_auth` & `zeek_conn` ghi 5 `source_ip` cho cùng tài khoản |
| 14 | Tài khoản ít hoạt động đột nhiên hoạt động nhiều | `t1078_activity_burst` | `lab_burst` (1 phiên ở pha nền) mở **8 phiên SSH liên tiếp** (`uname -a; id; sleep 1`) | `session_count_zscore` tăng vọt + 8 flow `SF` cổng `22` → ML `T1078/RandomForest` (`p >= 0.79`) |
| 15 | Đăng nhập thành công sau chuỗi thất bại đáng ngờ | `t1078_fail_then_ok` | `lab_victim` có **15 lỗi SSH** rồi ngay sau đó **5 phiên SSH thành công** (`sleep 1`) | Kích hoạt đồng thời **SQL `T1078`** (`sshd_auth`), **ML `T1110`** (`sshd_auth`) và **ML `T1078`** (`zeek_conn` cổng 22) |

---

## 3. Bước 0 — Chuẩn bị máy chạy AI Event Search (Windows)

1. Khởi động hệ thống AES và bảo đảm backend đang lắng nghe cổng `8000` và frontend ở `5173`:
   ```powershell
   docker compose up -d
   Invoke-RestMethod http://localhost:8000/health
   ```
2. Mở Windows Firewall cho cổng `8000` trên mạng Private (để Ubuntu VMware hoặc WSL2 gửi batch log về backend):
   ```powershell
   # Chạy bằng PowerShell (Run as Administrator)
   New-NetFirewallRule -DisplayName "AES Backend 8000" `
     -Direction Inbound -Protocol TCP -LocalPort 8000 `
     -Profile Private -Action Allow
   ```
3. *(Khuyến nghị cho T1078 ngoài giờ)* Đặt `ML_TIMEZONE=Asia/Ho_Chi_Minh` trong file `.env` (mặc định là `UTC`) rồi restart backend (`docker compose up -d backend`).
   - Nếu demo vào **ban ngày** (07:00–19:59 giờ Việt Nam) mà muốn `off_hours_ratio = 1.0`, **không cần đổi đồng hồ VM/WSL2** — chỉ cần tạm đặt `ML_TIMEZONE=America/New_York` (lệch ~11–12 tiếng) rồi đổi lại sau khi demo xong.
4. Tạo 1 cặp SSH key riêng cho lab trên máy phát kiểm thử (Windows PowerShell hoặc WSL2):
   ```powershell
   ssh-keygen -t ed25519 -N "" -f .\lab_test_key
   ```
   > **Cơ chế an toàn không dùng mật khẩu SSH:**
   > - `lab_test_key.pub` được cài cho 6 tài khoản `lab_*` để sinh phiên hợp lệ thật (`Accepted publickey` + Zeek flow `SF` cổng `22`).
   > - Khi chạy các kịch bản T1110, `run_ubuntu_lab_attack.py` tự sinh 1 khoá tạm **chưa đăng ký** để gọi `ssh -o BatchMode=yes -o PasswordAuthentication=no` — OpenSSH (`LogLevel VERBOSE`) ghi đúng dòng `Failed publickey for lab_victim from <IP>` và `Invalid user lab_unknown_01 from <IP>`, khớp 100% `mappings/sources/sshd_auth.yaml`, sau đó tự xoá khoá tạm khi kết thúc.

---

## 4. Bước 1 — Chuẩn bị máy mục tiêu Ubuntu (VMware hoặc WSL2)

Copy `scripts/lab_attack_ubuntu/setup_ubuntu_victim.sh` và `lab_test_key.pub` vào Ubuntu VMware (hoặc mở trực tiếp trong WSL2 qua `/mnt/c/AI_Event_Search/...`).

### 4.1. Trường hợp Ubuntu trên VMware (NAT hoặc Bridged)

```bash
# Thay <WINDOWS_IP> bằng IP máy Windows trên VMnet8 (NAT) hoặc LAN (Bridged)
sudo bash setup_ubuntu_victim.sh \
  --pubkey-file ./lab_test_key.pub \
  --aes-url http://<WINDOWS_IP>:8000
```
*(Tuỳ chọn: thêm `--enable-ufw` nếu muốn Zeek ghi trạng thái `S0` thay vì `REJ`; cả hai đều cho `T1046/XGBoost ≈ 0.99–1.00`.)*

### 4.2. Trường hợp Ubuntu trên WSL2

```bash
cd /mnt/c/AI_Event_Search
sudo bash scripts/lab_attack_ubuntu/setup_ubuntu_victim.sh \
  --pubkey-file ./lab_test_key.pub \
  --aes-url http://127.0.0.1:8000
```

> **Lưu ý riêng cho WSL2:**
> - Nếu WSL2 chưa bật `systemd`, lần chạy đầu tiên script sẽ tự ghi `[boot] systemd=true` vào `/etc/wsl.conf` và dừng lại hướng dẫn bạn chạy `wsl --shutdown` trên Windows PowerShell, sau đó mở lại Ubuntu WSL2 và chạy lại đúng lệnh trên.
> - Script tự chèn `redef ignore_checksums = T;` vào `/opt/zeek/share/zeek/site/local.zeek` để tránh lỗi card ảo VMware (`ens33`) / WSL2 (`eth0`) bật checksum offload làm Zeek bỏ rơi gói tin.
> - Cuối quá trình chạy, script sẽ in sẵn **IP mục tiêu (`--target`)** và **AES Backend URL đang thông** để bạn dùng ở Bước 2 & Bước 3.

---

## 5. Bước 2 — Cài song song 2 Collector thật trên Ubuntu

1. Mở UI AES tại `http://localhost:5173/collectors` (**Thu log liên tục**).
2. Ở ô **Địa chỉ máy chủ AES**, điền đúng URL đang thông từ Bước 1:
   - VMware NAT/Bridged: `http://<WINDOWS_IP>:8000`
   - WSL2: `http://127.0.0.1:8000` (hoặc `http://<WSL_GATEWAY_IP>:8000`)
3. Cài **đồng thời cả 2 collector** trên máy Ubuntu (2 dịch vụ systemd độc lập, không đè nhau):
   - Chọn **`Linux (Auth)`** (`sshd_auth`) → bấm **Sao chép lệnh** → dán chạy trong Ubuntu (tạo dịch vụ `aes-collector`).
   - Chọn **`Zeek (Linux)`** (`zeek_conn`) → bấm **Sao chép lệnh** → dán chạy trong Ubuntu (tạo dịch vụ `aes-collector-zeek`).
4. Kiểm tra trên Ubuntu và trên UI `/collectors`:
   ```bash
   sudo systemctl status aes-collector aes-collector-zeek --no-pager
   ls -lh /opt/zeek/logs/current/conn.log
   ```
   Xác nhận cả 2 collector hiển thị trạng thái **Đang gửi** trên UI.

---

## 6. Bước 3 — Chạy đủ 15 kịch bản kiểm thử telemetry thật

### 6.1. Kiểm tra trước bằng `--dry-run` (không gửi gói mạng, không sửa card mạng)

```powershell
uv run python scripts/lab_attack_ubuntu/run_ubuntu_lab_attack.py `
  --target <UBUNTU_IP> `
  --authorized-key .\lab_test_key `
  --multi-ip `
  --dry-run
```

### 6.2. Chạy thật đủ 15 kịch bản + pha nền (`baseline`)

- **Từ Windows PowerShell (Run as Administrator — Mô hình A hoặc B):**
  ```powershell
  uv run python scripts/lab_attack_ubuntu/run_ubuntu_lab_attack.py `
    --target <UBUNTU_IP> `
    --authorized-key .\lab_test_key `
    --multi-ip `
    --manifest .\lab_manifest.json
  ```
- **Từ Ubuntu WSL2 tới Ubuntu VMware (Mô hình C — khuyên dùng cho `--multi-ip`):**
  ```bash
  sudo python3 /mnt/c/AI_Event_Search/scripts/lab_attack_ubuntu/run_ubuntu_lab_attack.py \
    --target <VMWARE_UBUNTU_IP> \
    --authorized-key /mnt/c/AI_Event_Search/lab_test_key \
    --multi-ip \
    --manifest /tmp/lab_manifest.json
  ```
- **Chạy lẻ từng kỹ thuật hoặc từng kịch bản:**
  ```powershell
  # Chỉ chạy 5 kịch bản T1046 (không cần chờ 3 phút baseline)
  uv run python scripts/lab_attack_ubuntu/run_ubuntu_lab_attack.py --target <UBUNTU_IP> --phases t1046 --multi-ip

  # Chỉ chạy 2 kịch bản cụ thể
  uv run python scripts/lab_attack_ubuntu/run_ubuntu_lab_attack.py `
    --target <UBUNTU_IP> `
    --authorized-key .\lab_test_key `
    --scenarios t1110_fail_then_success,t1078_fail_then_ok
  ```

---

## 7. Bước 4 — Nguồn Web Authentication & Windows Security (Tuỳ chọn mở rộng)

### 7.1. Nạp Web Authentication Log thật (`apache_access`)

Trong lúc chạy T1110, dịch vụ `aes-lab-web.service` trên cổng `8080` của Ubuntu đã ghi toàn bộ request HTTP `200`/`401`/`429` theo chuẩn Apache Combined Log tại `/var/log/aes-lab-web/access.log`.

1. Lấy file `/var/log/aes-lab-web/access.log` từ Ubuntu (qua `scp` với VMware hoặc đọc trực tiếp trong WSL2).
2. Mở UI AES → **Nạp log (`/ingest`)** → chọn nguồn **`Apache Access (apache_access)`** → tải file `access.log` lên.
   - Đạt `parse_rate = 100%`, `blocking_errors = 0`.

### 7.2. Kiểm thử Windows Security Event Logs (`winsec_logon`, Event ID `4624`/`4625`)

> **Cảnh báo:** Chỉ chạy bên trong **Windows Sandbox** hoặc **Windows VM**, không chạy lên máy Windows chính.

1. Trong Windows Sandbox / VM, cài collector **`Windows (Auth)`** (`winsec_logon`) từ UI `/collectors`.
2. Chạy script companion trong PowerShell (Admin) của Sandbox / VM:
   ```powershell
   # Kiểm tra trước
   .\scripts\lab_attack_ubuntu\run_windows_auth_lab.ps1 -DryRun

   # Chạy thật (T1110 + T1078 -> Event ID 4625 & 4624)
   .\scripts\lab_attack_ubuntu\run_windows_auth_lab.ps1 -Phases all
   ```

---

## 8. Bước 5 — Checklist kiểm chứng phát hiện thật trên AI Event Search

Chờ **25–30 giây** để Collector đẩy lô cuối và ClickHouse cập nhật Materialized View (`v_scan_1m`, `v_auth_1m`, `v_session_1m`), sau đó kiểm tra 4 tầng:

1. **Tầng Thu thập (`/collectors`):**
   - `aes-collector` (`sshd_auth`) và `aes-collector-zeek` (`zeek_conn`) (và `winsec_logon` nếu chạy Sandbox) đều tăng số sự kiện đã nhận.
2. **Tầng SQL Probes (`/dashboard`):**
   - Bấm **Làm mới** → xác nhận xuất hiện đầy đủ cảnh báo cho cả 3 kỹ thuật:
     - **`T1046`** (quét ≥ 20 cổng/phút & nhiều host).
     - **`T1110`** (≥ 20 lỗi từ 1 IP và nhánh spray `T1110.003` với `unknown_user >= 50%`).
     - **`T1078`** (đăng nhập thành công sau chuỗi ≥ 10 thất bại trong 60 phút).
3. **Tầng ML Detection (`/dashboard` → khối `ML Shadow` / `Chấm điểm ML`):**
   - Bấm **Chấm điểm ML** (hoặc chạy CLI `uv run --group ml python scripts/run_ml_shadow.py --techniques all --tenant <tenant>`):
     - **`T1046 · XGBoost`** (ngưỡng `0.15`): vượt ngưỡng (`p ≈ 0.99–1.00`) trên các cửa sổ quét thật từ `zeek_conn`.
     - **`T1110 · XGBoost`** (ngưỡng `0.80`): vượt ngưỡng (`p ≈ 0.94`) trên cửa sổ xác thực thất bại và `fail_then_success` từ `sshd_auth` / `winsec_logon`.
     - **`T1078 · RandomForest`** (ngưỡng `0.65`): vượt ngưỡng (`p >= 0.79`) trên cửa sổ phiên SSH `SF` cổng `22` từ `zeek_conn` (`t1078_activity_burst` & `t1078_fail_then_ok`).
4. **Tầng Security Agent & Báo cáo:**
   - Từ mỗi cảnh báo bấm **`Điều tra →`** (chế độ `Advisory` hoặc `Hybrid`) → kiểm tra Agent tự truy vấn ClickHouse đối chiếu `source_ip`, chuỗi sự kiện gốc và xuất báo cáo **PDF**.

---

## 9. Bước 6 — Dọn sạch hoàn toàn sau khi kiểm thử

```bash
# 1. Trên Ubuntu (VMware hoặc WSL2): gỡ 6 user lab_*, config SSH, 24 IP phụ, web lab, block Zeek
sudo bash scripts/lab_attack_ubuntu/setup_ubuntu_victim.sh --cleanup
```

```powershell
# 2. Trong Windows Sandbox / VM (nếu có chạy): xoá 5 tài khoản lab_win_*
.\scripts\lab_attack_ubuntu\run_windows_auth_lab.ps1 -Cleanup

# 3. Trên máy phát kiểm thử: xoá cặp khoá SSH lab tạm
Remove-Item .\lab_test_key, .\lab_test_key.pub -ErrorAction SilentlyContinue
```

---

## 10. Xử lý sự cố thường gặp

| Triệu chứng | Nguyên nhân | Cách khắc phục |
|---|---|---|
| Zeek đang chạy nhưng `/opt/zeek/logs/current/conn.log` rỗng | Card ảo VMware `ens33` / WSL2 `eth0` bật checksum offload | Kiểm tra `/opt/zeek/share/zeek/site/local.zeek` có `redef ignore_checksums = T;`, chạy lại `sudo /opt/zeek/bin/zeekctl deploy`. |
| WSL2 báo lỗi `System has not been booted with systemd` | WSL2 chưa bật `systemd=true` | Chạy `setup_ubuntu_victim.sh`, sau đó chạy `wsl --shutdown` trên Windows PowerShell và mở lại WSL2. |
| Collector không gửi được về `:8000` | Windows Firewall chặn chiều vào cổng `8000` | Chạy lệnh `New-NetFirewallRule ... -LocalPort 8000` ở Bước 0 bằng PowerShell Admin. |
| `T1078` SQL có cảnh báo nhưng ML `T1078/RandomForest` dưới `0.65` | Chưa cài song song `zeek_conn` hoặc chưa truyền `--authorized-key` | Cài cả `zeek_conn` để bắt flow `SF` cổng `22` (có `duration`/`bytes`), và truyền `--authorized-key .\lab_test_key`. |
| `--multi-ip` báo `single-IP mode` | Chưa chạy quyền Admin (Windows) hoặc `sudo` (WSL2/Linux) | Mở PowerShell **Run as Administrator** hoặc chạy `sudo python3 ...` trên WSL2. |

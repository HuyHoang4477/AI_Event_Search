# Ubuntu (VMware & WSL2) + Windows Sandbox Live SIEM Telemetry Lab

Bộ script kiểm thử phát hiện thực tế cho **AI Event Search**, phủ đủ **15/15 đặc trưng hành vi** của **T1046**, **T1110** và **T1078** với lưu lượng và log thật đi qua Collector thật → ClickHouse → SQL Probes + 3 ML Models + Security Agent.

Xem hướng dẫn đầy đủ từng bước (gồm cả 3 mô hình VMware/WSL2, Windows Firewall, cài Collector, kiểm chứng 4 tầng và xử lý sự cố) tại:
- [`docs/ubuntu_vmware_wsl_live_attack_lab.md`](../../docs/ubuntu_vmware_wsl_live_attack_lab.md)

## Thành phần

| File | Vai trò |
|---|---|
| `setup_ubuntu_victim.sh` | Chuẩn bị & dọn dẹp (`--cleanup`) máy mục tiêu Ubuntu (tự nhận diện **VMware** vs **WSL2**, kiểm tra `systemd`, cài `zeek-lts` kèm `redef ignore_checksums = T;`, tạo 6 user non-sudo `lab_*` dùng SSH publickey, gắn 24 IP đích phụ `10.250.46.10–33/24`, chạy `aes-lab-web :8080`). |
| `run_ubuntu_lab_attack.py` | CLI điều phối chạy đủ 15 kịch bản + `baseline` từ Windows Host hoặc Ubuntu WSL2 (`--dry-run`, `--multi-ip`, `--phases`, `--scenarios`, `--manifest`). Chỉ cho phép IPv4 **RFC 1918**. |
| `scenarios.py` | Định nghĩa chi tiết 15 kịch bản hành vi (`5 T1046 + 5 T1110 + 5 T1078`) và pha `baseline`. |
| `net_helpers.py` | Guardrail RFC 1918, `TempMultiIPManager` (Windows NetTCPIP theo `InterfaceIndex` & Linux/WSL2 `ip`), `SshTelemetryClient` (`BatchMode=yes`, `PasswordAuthentication=no`), `HttpTelemetryClient` và `TcpProbeClient`. |
| `run_windows_auth_lab.ps1` | Script companion cho **Windows Sandbox / Windows VM** sinh Event ID `4624`/`4625` thật qua collector `winsec_logon` (`-Scenario`, `-Phases`, `-DryRun`, `-Cleanup`). |

## Chạy nhanh (Quick Start)

```powershell
# 1. Tạo cặp SSH key riêng cho lab
ssh-keygen -t ed25519 -N "" -f .\lab_test_key
```

**2. Chuẩn bị máy Ubuntu mục tiêu**

- **Ubuntu VMware:** máy ảo không tự có repo. Tạo thư mục `~/aes-lab` rồi chép vào đó hai file `setup_ubuntu_victim.sh` và `lab_test_key.pub` (ví dụ qua VMware Shared Folders). Mở terminal trong thư mục đó:
  ```bash
  sudo bash ./setup_ubuntu_victim.sh \
    --pubkey-file ./lab_test_key.pub \
    --aes-url http://<WINDOWS_IP>:8000
  ```
- **Ubuntu WSL2:** repo trên ổ D: của Windows truy cập được dưới `/mnt/d`. Có thể chạy script trực tiếp từ repo:
  ```bash
  REPO=/mnt/d/porject/AI_Event_Search/AI_Event_Search
  sudo bash "$REPO/scripts/lab_attack_ubuntu/setup_ubuntu_victim.sh" \
    --pubkey-file "$REPO/lab_test_key.pub" \
    --aes-url http://127.0.0.1:8000
  ```

Lệnh `setup_ubuntu_victim.sh` chạy **trên Ubuntu mục tiêu**. Sau khi setup xong, cài hai collector Linux (Auth) và Zeek (Linux) từ UI `http://localhost:5173/collectors`. Runner `run_ubuntu_lab_attack.py` chạy **trên Windows host** ở bước kế tiếp; chỉ chạy runner từ WSL2 nếu đó là lựa chọn lab của bạn.

```powershell
# 3. Kiểm tra dry-run rồi chạy thật (Windows PowerShell Admin hoặc sudo python3 trên WSL2)
uv run python scripts/lab_attack_ubuntu/run_ubuntu_lab_attack.py --target <UBUNTU_IP> --authorized-key .\lab_test_key --multi-ip --dry-run
uv run python scripts/lab_attack_ubuntu/run_ubuntu_lab_attack.py --target <UBUNTU_IP> --authorized-key .\lab_test_key --multi-ip --manifest .\lab_manifest.json
```

**4. Chạy riêng một scenario Windows** (chỉ trong Windows Sandbox/VM cô lập):

```powershell
# Xem trước, không tạo logon events
.\scripts\lab_attack_ubuntu\run_windows_auth_lab.ps1 `
  -Scenario t1110_password_spray -DryRun

# Chạy đúng một scenario; -Scenario được ưu tiên hơn -Phases
.\scripts\lab_attack_ubuntu\run_windows_auth_lab.ps1 `
  -Scenario t1110_password_spray
```

Các giá trị `-Scenario` hợp lệ: `t1110_single_ip`, `t1110_single_account`,
`t1110_password_spray`, `t1110_rate_spike`, `t1110_fail_then_success`,
`t1078_baseline_valid`, `t1078_off_hours_check`, `t1078_activity_burst`,
`t1078_fail_then_ok`. Dùng `-Phases t1110` hoặc `-Phases t1078` để chạy cả nhóm.

```bash
# 5. Dọn sạch sau khi hoàn tất (chạy trên Ubuntu mục tiêu, trong thư mục đã chép script)
sudo bash ./setup_ubuntu_victim.sh --cleanup
```

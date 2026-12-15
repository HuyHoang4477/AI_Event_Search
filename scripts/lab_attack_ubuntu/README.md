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
| `run_windows_auth_lab.ps1` | Script companion cho **Windows Sandbox / Windows VM** sinh Event ID `4624`/`4625` thật qua collector `winsec_logon` (`-DryRun`, `-Cleanup`). |

## Chạy nhanh (Quick Start)

```powershell
# 1. Tạo cặp SSH key riêng cho lab
ssh-keygen -t ed25519 -N "" -f .\lab_test_key
```

```bash
# 2. Bên trong Ubuntu VMware hoặc Ubuntu WSL2
sudo bash scripts/lab_attack_ubuntu/setup_ubuntu_victim.sh \
  --pubkey-file ./lab_test_key.pub \
  --aes-url http://<WINDOWS_IP>:8000
# Sau đó cài 2 collector Linux (Auth) và Zeek (Linux) từ UI http://localhost:5173/collectors
```

```powershell
# 3. Kiểm tra dry-run rồi chạy thật (Windows PowerShell Admin hoặc sudo python3 trên WSL2)
uv run python scripts/lab_attack_ubuntu/run_ubuntu_lab_attack.py --target <UBUNTU_IP> --authorized-key .\lab_test_key --multi-ip --dry-run
uv run python scripts/lab_attack_ubuntu/run_ubuntu_lab_attack.py --target <UBUNTU_IP> --authorized-key .\lab_test_key --multi-ip --manifest .\lab_manifest.json
```

```bash
# 4. Dọn sạch sau khi hoàn tất
sudo bash scripts/lab_attack_ubuntu/setup_ubuntu_victim.sh --cleanup
```

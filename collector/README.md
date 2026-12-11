# Endpoint collector

Agent đọc log đăng nhập **SSH** trên máy Linux (`sshd_auth`) hoặc **Windows Security**
(`winsec_logon`: 4624 đăng nhập OK, 4625 thất bại, 4634 đăng xuất) và gửi liên tục về hệ thống.

## Cách hoạt động
- Mỗi chu kỳ (mặc định 15 s): heartbeat → đọc log mới → gửi lô ≤ 1000 dòng.
- Mỗi dòng được **chuẩn hoá timestamp sang ISO 8601 UTC** trước khi gửi; chuỗi gốc
  giữ trong `aes_raw_ts="..."` (lưu ở `extra_fields["sshd.raw_ts"]`) để đối chiếu.
- **Checkpoint** (`state.json`, ghi nguyên tử) chỉ tiến sau khi server nhận lô.
  Lỗi giữa chừng → gửi lại từ đúng chỗ; server bỏ sự kiện trùng (`event_id`).
- Mỗi lần gọi `/api/collectors/batch` tạo **một `ingest_job`**; tên job chứa
  `run=<id lần chạy>` và `batch=<id lô>`. Không có job theo từng bản ghi.

## Cài thành dịch vụ chạy nền (khuyến nghị)
Một lệnh, chạy trên máy cần theo dõi (bấm **Tạo lệnh cài** ở trang **Thu log liên tục**). Lệnh chứa
**mã cài đặt** 24 giờ dùng cho nhiều máy: agent tự báo tên máy, đổi mã lấy token riêng (`--enroll`)
và ghi vào file cấu hình. Cài lại trên cùng máy (theo `machine_id` băm) nhận lại đúng collector cũ. Script và
mã agent tải từ server (`GET /api/collectors/install.ps1 | install.sh | agent.zip`), không cần git/pip.
Agent tự chạy khi bật máy, vẫn gửi log khi đóng cửa sổ, đăng xuất hay khởi động lại.
Chạy lại cùng lệnh để cập nhật (giữ checkpoint, không gửi trùng).

```powershell
# Windows — PowerShell "Run as administrator". Script tự tải Python 3.12 bản nhúng (kiểm SHA-256)
# vào C:\Program Files\AESCollector\python; tác vụ nền "AES Collector" chạy bằng SYSTEM;
# cấu hình + log ở C:\ProgramData\AESCollector.
& ([scriptblock]::Create((irm "https://server/api/collectors/install.ps1"))) -Url "https://server" -Code "<mã cài đặt>"
& ([scriptblock]::Create((irm "https://server/api/collectors/install.ps1"))) -Url "https://server" -Uninstall
```

```sh
# Linux (systemd) — dùng python3 có sẵn (>= 3.10): user aes-collector, mã ở /opt/aes-collector,
# cấu hình /etc/aes-collector/collector.env
curl -fsSL https://server/api/collectors/install.sh | sudo bash -s -- --url https://server --code <mã cài đặt>
curl -fsSL https://server/api/collectors/install.sh | sudo bash -s -- --uninstall
```

Cả hai script chạy thử một chu kỳ (`--once`) trước khi bật dịch vụ; lỗi URL, token hay quyền đọc log
hiện ngay trên cửa sổ lệnh. Windows có thêm trigger lặp 5 phút để tự chạy lại nếu agent bị tắt.
Khi phát triển có thể chạy thẳng file: `collector/install/install.ps1` / `install.sh` dùng mã tại chỗ.

## Chạy tay (thử nghiệm)
1. Tenant cần mapping `sshd_auth` **phiên bản ≥ 2** đã duyệt (nạp lại mẫu nguồn nếu
   đang dùng bản cũ — server trả 409 nếu mapping quá cũ).
2. Admin gọi `POST /api/collectors/provision` (`source_key`, `collector_key`,
   `host_name`, `os_name`) → nhận token (hiện **một lần**).
3. Trên máy Linux (Python 3.10+, không cần thư viện ngoài):

```sh
export AES_URL="https://your-server"
export AES_COLLECTOR_TOKEN="token"
python3 -m collector.agent --dry-run --once   # thử: đọc và in, không gửi
python3 -m collector.agent                    # chạy thật
```
Chạy như dịch vụ: xem `collector/aes-collector.service` (systemd).

## Zeek network (zeek_conn)

MVP thu một file Zeek conn.log dạng TSV trên Linux. Tenant cần tạo nguồn
zeek_conn từ mapping mappings/sources/zeek_conn.yaml và duyệt mapping trước
khi enroll agent. Mapping này cũng được thêm vào thư viện mẫu sau khi seed templates.

Trên trang Thu log liên tục, chọn Zeek (Linux), nhập đường dẫn conn.log
(mặc định /opt/zeek/logs/current/conn.log) rồi chạy lệnh tạo ra trên máy Zeek.
Agent chạy bằng user aes-collector. Installer thử cấp quyền đọc giới hạn bằng
setfacl; nếu vẫn không đọc được, installer báo đường dẫn và quyền cần cấp.

Mỗi batch TSV gửi kèm header #fields để server parse độc lập. Checkpoint lưu inode
và byte offset. Nếu phát hiện file .1 đã rotate, agent đọc nốt file cũ trước khi
chuyển sang file đang hoạt động. Parser TSV hiện có xử lý - và (empty) thành rỗng.

Chạy thử thủ công sau khi cấu hình source và token:
    AES_SOURCE=zeek_conn python3 -m collector.agent --zeek-log-file /opt/zeek/logs/current/conn.log --dry-run --once

Dịch vụ systemd của Zeek chạy tách biệt (`aes-collector-zeek`, cấu hình `/etc/aes-collector/zeek_conn.env`, state `/var/lib/aes-collector-zeek`) nên có thể chạy song song với `sshd_auth` (`aes-collector`) trên cùng một máy Linux.

Phạm vi hiện tại chỉ gồm conn.log. Chưa thu dns.log, http.log, SSL/TLS hoặc Zeek
JSON; collector cung cấp sự kiện network để dùng cho detection, không tự phát hiện scan.

## Windows (`winsec_logon`)
Cần Python 3.10+, copy thư mục `collector\` sang máy, rồi chạy
**PowerShell bằng quyền Administrator** (hoặc tài khoản thuộc nhóm *Event Log Readers*):

```powershell
$env:AES_URL="http://<máy-chủ>:8000"; $env:AES_COLLECTOR_TOKEN="<token>"
python -m collector.agent --dry-run --once   # thử: đọc và in, không gửi
python -m collector.agent                    # chạy thật
```
Backfill dùng `TimeCreated` của sự kiện; checkpoint là `RecordId` (đọc cũ → mới). Thiếu quyền
đọc Security log thì agent báo lỗi rõ ràng (và lỗi lên được trang Collectors), không im lặng.
Tenant cần mapping `winsec_logon` đã duyệt. Ghi chú: 4624 gồm cả đăng nhập của dịch vụ/hệ thống
(SYSTEM, `DWM-1`, tài khoản máy `$`) nên số lượng lớn.

## Windows Network (`win_network`)
Thu log kết nối mạng từ Windows Security Filtering Platform (**Event ID `5156`** allowed, **`5157`** blocked),
chuẩn hoá về cùng nhóm `network` như Zeek `conn.log` trên Linux để phục vụ điều tra và phát hiện quét cổng (T1046).

1. Bật audit policy trong PowerShell Admin (dùng GUID để chạy đúng mọi ngôn ngữ Windows):
   ```powershell
   auditpol /set /subcategory:"{0CCE9226-69AE-11D9-BED3-505054503030}" /success:enable /failure:enable
   ```
2. Duyệt mapping `win_network` (`mappings/sources/win_network.yaml`) cho tenant.
3. Cài song song với `winsec_logon` bằng `-Source win_network` (tạo tác vụ riêng `AES Collector Network`,
   cấu hình `win_network.env`, state `state-network`):
   ```powershell
   & ([scriptblock]::Create((irm "https://server/api/collectors/install.ps1"))) -Url "https://server" -Code "<mã cài đặt>" -Source "win_network"
   ```
   Mặc định `AES_WIN_NET_SKIP_LOOPBACK=1` bỏ qua kết nối loopback (`127.0.0.1`/`::1`) để giảm nhiễu; đặt `0` nếu muốn thu cả loopback.

## Backfill lần đầu
`AES_BACKFILL` (hoặc `--backfill`), **chỉ áp dụng khi chưa có `state.json`**:

| Giá trị | Ý nghĩa |
|---|---|
| `24h` (mặc định), `7d`, `30d` | lùi theo khoảng đó |
| `all` | toàn bộ journal/file |
| `custom:2026-03-01T00:00:00Z..2026-03-07T00:00:00Z` | khoảng tuỳ chọn; xong thì chuyển sang chạy liên tục (bỏ phần sau `..` để không có mốc kết thúc) |

Khoảng backfill được chốt vào `state.json` ở lần đầu. Muốn đặt lại: dừng agent,
xoá `state.json` (nạp lại sẽ không trùng nhờ khử trùng theo `event_id`).

## Biến môi trường
`AES_URL`, `AES_COLLECTOR_TOKEN` (bắt buộc) · `AES_SOURCE` (`sshd_auth`, `winsec_logon`, `win_network`, `zeek_conn`) · `AES_WIN_NET_SKIP_LOOPBACK` (1) ·
`AES_LINUX_MODE` (`journald` | `file`) · `AES_SYSLOG_FILE` (`/var/log/auth.log`) · `AES_ZEEK_LOG_FILE` (`/opt/zeek/logs/current/conn.log`) ·
`AES_STATE_DIR` (`~/.aes-collector`) · `AES_POLL_SEC` (15) · `AES_BATCH_SIZE` (1000) ·
`AES_BACKFILL` (24h) · `AES_VERIFY_TLS` (1) · `AES_LOG_FILE` (trống = chỉ in console).

Các biến này cũng đặt được trong file `KEY=VALUE` truyền bằng `--config <file>` (hoặc
`AES_CONFIG=<file>`); script cài dịch vụ dùng cách này. Thứ tự ưu tiên: biến môi trường >
file cấu hình > mặc định.

Hành vi khi lỗi: lỗi mạng/API → thử lại với backoff 5 s → 5 phút (có jitter) và báo
lỗi cục bộ lên server qua heartbeat; token bị thu hồi (401) → thoát mã 2; nhận
SIGTERM/SIGINT → dừng sạch sau lô hiện tại.

## Quản trị (admin)
`GET /api/collectors` · `POST /api/collectors/{id}/pause|resume|revoke|rotate-token`.
`last_error` chỉ được xoá khi có lô thành công. Collector `paused` bị server từ chối (403).

## Thêm nguồn mới (`sudo`, `auditd`, ...)
Viết lớp có `key`, `supported()`, `read(state, cfg, limit) -> Chunk` (xem
`collector/sshd.py`) và đăng ký vào `SOURCES` trong `collector/agent.py`; thêm
nguồn vào `SUPPORTED` ở `app/api/routes_collectors.py`. Vòng gửi, checkpoint,
backfill dùng chung.

## Giới hạn đã biết
- Chạy hai agent cùng `state.json` chưa có khoá; dùng một agent mỗi `AES_STATE_DIR`.
- File mode lấy giờ địa phương của máy chạy agent để đổi sang UTC.
- Dòng cuối của file không có `\n` (không còn được ghi) sẽ không được đọc.

## Kiểm tra nhanh & kịch bản test cho team

### 1. Linux SSH (`sshd_auth`) — chạy được ngay trên WSL2 Ubuntu (đã bật `systemd=true`)
```sh
# Bật SSH server (nếu chưa có)
sudo apt update && sudo apt install -y openssh-server
sudo systemctl enable --now ssh

# Theo dõi log SSH và log collector theo thời gian thực
journalctl -u ssh -f
journalctl -u aes-collector -f

# Kịch bản test đăng nhập sai (nhập mật khẩu sai 2-3 lần) và đăng nhập đúng
ssh -o PreferredAuthentications=password -o PubkeyAuthentication=no test_sai@localhost
ssh localhost
```

### 2. Linux Zeek (`zeek_conn`) — chạy song song với SSH (`aes-collector-zeek`)
```sh
# Cài Zeek trên Ubuntu 22.04 / 24.04 / WSL2 (tự nhận bản Ubuntu + card mạng mặc định)
VER=$(lsb_release -rs)
IFACE=$(ip route | awk '/default/ {print $5; exit}')
echo "deb http://download.opensuse.org/repositories/security:/zeek/xUbuntu_${VER}/ /" | sudo tee /etc/apt/sources.list.d/security:zeek.list
curl -fsSL "https://download.opensuse.org/repositories/security:/zeek/xUbuntu_${VER}/Release.key" | gpg --dearmor --yes | sudo tee /etc/apt/trusted.gpg.d/security_zeek.gpg >/dev/null
sudo apt update && sudo DEBIAN_FRONTEND=noninteractive apt install -y zeek-lts
sudo sed -i "s/^interface=.*/interface=${IFACE}/" /opt/zeek/etc/node.cfg
sudo /opt/zeek/bin/zeekctl deploy
curl -sI https://example.com >/dev/null || true

# Kiểm tra file conn.log và log collector Zeek
head -n 10 /opt/zeek/logs/current/conn.log
journalctl -u aes-collector-zeek -f

# Kịch bản test quét cổng (T1046)
nmap -sT -p 22,80,443,8080,3306 127.0.0.1
```

### 3. Windows Network (`win_network`) — chạy song song với `winsec_logon`
```powershell
# Bật audit policy 5156/5157 (PowerShell Run as administrator)
auditpol /set /subcategory:"{0CCE9226-69AE-11D9-BED3-505054503030}" /success:enable /failure:enable

# Kiểm tra sự kiện 5156/5157 mới nhất trên máy Windows
Get-WinEvent -LogName Security -MaxEvents 5 -FilterXPath "*[System[(EventID=5156 or EventID=5157)]]"

# Tạo kết nối mạng thử
Test-NetConnection -ComputerName 8.8.8.8 -Port 53
```

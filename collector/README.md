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
`AES_URL`, `AES_COLLECTOR_TOKEN` (bắt buộc) · `AES_SOURCE` (`sshd_auth`) ·
`AES_LINUX_MODE` (`journald` | `file`) · `AES_SYSLOG_FILE` (`/var/log/auth.log`) ·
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

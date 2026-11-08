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

## Cài đặt
1. Tenant cần mapping `sshd_auth` **phiên bản ≥ 2** đã duyệt (nạp lại mẫu nguồn nếu
   đang dùng bản cũ — server trả 409 nếu mapping quá cũ).
2. Admin gọi `POST /api/collectors/provision` (`source_key`, `collector_key`,
   `host_name`, `os_name`) → nhận token (hiện **một lần**).
3. Trên máy Linux (Python 3.12+, `pip install httpx`):

```sh
export AES_URL="https://your-server"
export AES_COLLECTOR_TOKEN="token"
python3 -m collector.agent --dry-run --once   # thử: đọc và in, không gửi
python3 -m collector.agent                    # chạy thật
```
Chạy như dịch vụ: xem `collector/aes-collector.service` (systemd).

## Windows (`winsec_logon`)
Cần Python 3.12+ và `pip install httpx`, copy thư mục `collector\` sang máy, rồi chạy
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
`AES_BACKFILL` (24h) · `AES_VERIFY_TLS` (1).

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

# Module Collector — thu log liên tục từ máy đầu cuối

> Dành cho thành viên mới trong nhóm. Cập nhật 08/11/2026 (nhánh `fix/collector`).
> Cách **cài và chạy** agent: [collector/README.md](../collector/README.md).
> Kế hoạch và nhật ký thực hiện: [plan_collector.md](plan_collector.md).

## 1. Collector là gì, dùng khi nào

Một chương trình nhỏ cài trên máy Linux hoặc Windows, đọc log **đăng nhập** của
máy đó và gửi liên tục về hệ thống. Khác với "Tải file lên" (một lần, thủ công):

| | Tải file lên | Collector |
|---|---|---|
| Khi nào | điều tra một lần, log xuất ra file | theo dõi liên tục nhiều máy |
| Ai làm | người dùng trên web | admin cấp token, cài agent trên máy |
| Nhớ đã đọc đến đâu | không | có (checkpoint `state.json`) |
| Biết máy ngừng gửi | không | có (online/offline, cảnh báo ở dashboard) |

Đợt này hỗ trợ **hai nguồn**:

| `source_key` | Máy | Đọc từ | Trạng thái |
|---|---|---|---|
| `sshd_auth` | Linux | journald hoặc `/var/log/auth.log` | đã kiểm thử (Docker + journald thật) |
| `winsec_logon` | Windows | Security log: 4624, 4625, 4634 | đã chạy thật trên 1 máy Windows |

Chỉ có đăng nhập **qua SSH** (Linux) — không gồm `sudo`, console, GUI. Các nguồn đó
sẽ thêm sau, xem mục 9.

## 2. Luồng dữ liệu

```
máy Linux/Windows                        máy chủ (FastAPI)                      kho
┌──────────────────┐   heartbeat      ┌─────────────────────────┐
│ collector/agent  │ ───────────────► │ POST /api/collectors/   │  Postgres: collectors, ingest_jobs
│  đọc log mới     │   batch (≤1000)  │   heartbeat | batch     │
│  chuẩn hoá giờ   │ ───────────────► │  _collector(): token →  │  ClickHouse: soc_unified_events,
│  gửi + checkpoint│                  │   mapping đã duyệt      │   event_raw, gold_* (MV tự cộng)
└──────────────────┘                  │  pipeline.ingest(       │
        ▲  state.json                 │    skip_existing=True)  │
        └─ chỉ tiến khi server nhận   └─────────────────────────┘
```

Server **không** tin agent về tenant: token → `collectors` → `source_id` + mapping
`approved` của đúng tenant. Dữ liệu đi qua **cùng đường ống** với mọi nguồn khác
(`pipeline.ingest`), nên có đủ kiểm chất lượng, `event_id` băm từ nội dung, bảng
đếm sẵn.

## 3. Giao thức giữa agent và server

### Dòng log đã chuẩn hoá (Linux)
Agent đổi mọi dòng sshd sang **ISO 8601 UTC** và giữ chuỗi giờ gốc để đối chiếu:

```
2026-03-07T03:12:41+00:00 mail sshd[24189]: Failed password for bob from 1.2.3.4 port 41928 ssh2 aes_raw_ts="Mar  7 03:12:41"
```

Vì sao: syslog BSD không có **năm** và không có **múi giờ**; để server đoán thì
dòng "Dec 31" gửi sau 0h ngày 1/1 bị gắn sang năm sau, và giờ địa phương bị coi là UTC.
Chuỗi gốc lưu ở `extra_fields["sshd.raw_ts"]`.

Mapping `sshd_auth` v2 nhận **cả** ISO lẫn dạng syslog cũ, nên nạp file tay vẫn chạy.
Mapping cũ hơn v2 **không bóc được** dòng mới → server trả **409** (xem mục 7).

### Windows
Agent gửi bản ghi JSON (`EventCode`, `TimeCreated` UTC, `Computer`, `TargetUserName`,
`SubStatus`, `RecordId`...). Mapping `winsec_logon` là nguồn `jsonl`.

### Gói tin
- `POST /api/collectors/batch` `{events: [...≤1000], agent_version, run_id, batch_id}`.
  Linux gửi chuỗi, Windows gửi đối tượng; sai kiểu so với mapping → 422.
- `POST /api/collectors/heartbeat` `{agent_version, os_name, error}`; `error` là lỗi
  cục bộ của agent (journalctl hỏng, thiếu quyền...) để hiện lên giao diện.

## 4. Agent (`collector/`)

| File | Vai trò |
|---|---|
| `agent.py` | CLI, vòng lặp, gửi lô, checkpoint, backoff, SIGTERM. Registry `SOURCES` |
| `common.py` | `Config`, `Backfill`, `Chunk`, giao diện `Source` |
| `sshd.py` | đọc journald/file, chuẩn hoá giờ, theo dõi xoay log |
| `windows.py` | đọc Security log bằng PowerShell |
| `aes-collector.service` | unit systemd mẫu |

### Backfill lần đầu
`AES_BACKFILL` / `--backfill`: `24h` (mặc định), `7d`, `30d`, `all`, hoặc
`custom:<từ>..<đến>`. **Chốt vào `state.json` ở lần chạy đầu** — khởi động lại
không tính lại từ "bây giờ". Muốn đặt lại: dừng agent, xoá `state.json`
(nạp lại không bị trùng nhờ khử trùng theo `event_id`).

### Checkpoint đúng nghĩa
`state.json` **chỉ tiến sau khi server nhận lô** (ghi nguyên tử + fsync). Lỗi giữa
chừng → lần sau gửi lại đúng lô đó. Mỗi chu kỳ đọc liên tục tới khi hết tồn đọng.

### Các chi tiết đã tính tới
- **journald**: không dùng `-n` (lấy *đuôi*); đọc N bản ghi **đầu** sau cursor bằng cách
  dừng tiến trình khi đủ. Lọc `-t sshd -t ssh`. `--since` và `--after-cursor` không
  đi chung được nên chỉ dùng `--since` khi chưa có cursor.
- **file**: chỉ nhận dòng đã có `\n`; xoay log bằng đổi tên (`auth.log.1`) thì đọc nốt
  file cũ rồi sang file mới; bị cắt ngắn (copytruncate) thì đọc lại từ đầu.
- **Năm/múi giờ**: giờ địa phương máy chạy agent → UTC; suy năm sao cho không rơi vào tương lai.
- **Windows**: đọc `-Oldest` (cũ → mới) để checkpoint `RecordId` không nhảy qua sự kiện
  chưa gửi; thiếu quyền đọc Security log thì **báo lỗi** (không im lặng trả về rỗng).
- **Lỗi**: backoff 5 s → 5 phút có jitter; 401 (token bị thu hồi) → thoát mã 2;
  SIGTERM/SIGINT → dừng sạch sau lô hiện tại. Console Windows được đặt UTF-8.

## 5. API (`app/api/routes_collectors.py`)

| Điểm cuối | Ai gọi | Việc |
|---|---|---|
| `POST /api/collectors/provision` | admin | tạo collector, trả token **một lần** (cần mapping đã duyệt, đủ phiên bản) |
| `GET /api/collectors` | người dùng của tenant | danh sách + online/offline/paused/disabled |
| `POST /api/collectors/{id}/pause` · `resume` | admin | tạm dừng / chạy lại |
| `POST /api/collectors/{id}/revoke` | admin | thu hồi vĩnh viễn (xoá băm token → agent nhận 401) |
| `POST /api/collectors/{id}/rotate-token` | admin | đổi token, token cũ hết hiệu lực ngay |
| `POST /api/collectors/heartbeat` | agent | báo còn sống, báo lỗi cục bộ |
| `POST /api/collectors/batch` | agent | nạp lô sự kiện |

Quy tắc đáng nhớ:
- Token lưu dạng **SHA-256**, không lưu bản rõ. `paused` → 403; `disabled`/sai → 401.
- `online` = đã gửi heartbeat trong `max(90 s, 3 × expected_interval_sec)`.
- Thao tác pause/revoke/rotate kiểm tra **tenant** (tenant khác → 404).
- Mapping được parse một lần và cache theo nội dung (`lru_cache`).

## 6. Dữ liệu

- **`collectors`** (+ migration `database/postgres/007_collector_runtime.sql`): thêm
  `last_error_at`, `last_batch_at`.
- **`last_error`**: heartbeat **không** xoá lỗi; chỉ xoá khi có lô thành công. (Trước đây
  heartbeat xoá lỗi mỗi 15 s nên giao diện gần như không thấy lỗi.)
- **`ingest_jobs`**: **mỗi lần gọi `/batch` = một job** (không theo từng bản ghi).
  `input_path` có dạng `agent:<collector_key> run=<id lần chạy> batch=<id lô>`.
- **Khử trùng lặp**: `/batch` gọi `pipeline.ingest(skip_existing=True,
  replace_partitions=False)`. Gửi lại cùng lô → "trùng N", số hàng không đổi, bảng gold
  không cộng dồn.
- `agent_id` của sự kiện = `aes-agent/<phiên bản thật>`.

## 7. Thay đổi mapping — cần nâng cấp tenant đang dùng

| Mapping | Phiên bản | Thay đổi |
|---|---|---|
| `sshd_auth` | 1 → **2** | nhận timestamp ISO UTC + `aes_raw_ts`; vẫn nhận syslog BSD |
| `winsec_logon` | 1 → **2** | bảng tra `SubStatus` thêm khoá **chữ thường**; `-` → rỗng |

Hai thay đổi nhỏ ở bộ máy ánh xạ:
- `engine._parse_time`: nhánh `syslog_bsd` nhận thêm ISO 8601 (quy về UTC).
- Phép biến đổi mới **`null_dash`** (`spec.Transform`): `"-"` → rỗng. Windows ghi `-` cho
  trường không áp dụng (vd. tài khoản ở màn hình khoá); không coi nó là một tài khoản.

**Với tenant đã có mapping cũ**: nạp lại mẫu nguồn (`python -m app.data.seed_templates`)
và duyệt bản mới. `sshd_auth` < v2 → `provision` và `/batch` trả **409** kèm hướng dẫn.
Số phiên bản được kiểm bằng `version:` **trong YAML**, không phải số hàng `mapping_rules.version`.

## 8. Kiểm thử

| File | Nội dung |
|---|---|
| `tests/test_collector_agent.py` | backfill, giờ/năm, file (dòng dở, xoay log, cắt ngắn), journald (giả `Popen`), checkpoint, Windows |
| `tests/test_collector_api.py` | gửi lại lô không nhân đôi, paused/token sai, mapping cũ, kiểu `events`, heartbeat không xoá lỗi, mapping Windows chữ thường |

Chạy: `uv run pytest tests/test_collector_agent.py tests/test_collector_api.py`
(không cần Docker). Thử tay: `python -m collector.agent --dry-run --once`.

Đã kiểm trên môi trường thật (Docker + máy Windows): nạp 133 dòng `sample_auth.log`,
chết trước khi ghi checkpoint rồi chạy lại (trùng 100%, số hàng không đổi), ghi tiếp, xoay log,
SIGTERM, pause/rotate/revoke, journald thật qua `logger -t sshd`, Windows 4624/4625.

## 9. Giới hạn và việc còn lại

- Trang `/collectors` **chưa có nút** pause/revoke/rotate (API đã có).
- Chưa có hướng dẫn chạy agent như dịch vụ Windows (Task Scheduler/NSSM).
- Hai agent dùng chung một thư mục state **chưa có khoá**.
- `event_id` có hậu tố `#n` theo thứ tự trong một lô: hai sự kiện **giống hệt** nằm ở hai
  lô khác nhau có thể bị đếm trùng. Rủi ro thấp.
- File mode lấy giờ **địa phương** của máy chạy agent; dòng cuối không có `\n` (không còn
  được ghi) sẽ không được đọc.
- Windows: 4624 gồm cả đăng nhập của dịch vụ/hệ thống nên số lượng lớn (dashboard có ô
  "Ẩn tài khoản hệ thống"). `SubStatus 0xc0000380` (có thể là sai PIN Windows Hello) chưa map.
- Thêm nguồn mới (`sudo`, `auditd`...): viết lớp `Source` (xem `collector/sshd.py`), đăng ký
  vào `SOURCES` ở `agent.py`, thêm vào `SUPPORTED` ở `routes_collectors.py` — vòng gửi,
  checkpoint, backfill dùng chung.

## 10. Bẫy đã vấp (để khỏi vấp lại)

1. **Windows `Get-WinEvent -MaxEvents`** trả mới nhất trước, mà checkpoint đặt = `RecordId`
   lớn nhất → mất vĩnh viễn log cũ khi tồn đọng. Luôn `-Oldest`.
2. **`journalctl -n`** lấy đuôi, và nó **không** đi cùng `--since` với `--after-cursor`.
3. **`SubStatus` chữ thường** trên Windows thật, trong khi file mẫu viết chữ hoa → bảng tra
   không bao giờ khớp. Kiểm mapping bằng sự kiện **thật**, không chỉ file mẫu.
4. **Kiểm phiên bản mapping nhầm** `mapping_rules.version` (số hàng DB) thay vì `version:` trong YAML.
5. **Heartbeat xoá `last_error`** → lỗi biến mất sau 15 s; và ép `status='active'` làm collector
   `paused` tự bật lại.
6. **Xoá dữ liệu test**: bảng `gold_*` là MV, xoá dòng gốc **không** trừ số đã cộng — phải drop
   partition `(tenant, source, tháng)` rồi nạp lại từ bảng chính.

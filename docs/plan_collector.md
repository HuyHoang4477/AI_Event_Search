# Kế hoạch: củng cố Collector (agent thu log trên máy đầu cuối)

> Mục tiêu: collector gửi log **không mất, không nhân đôi**, báo lỗi **thấy được trên giao diện**, và cài đặt được như một dịch vụ thật.
> Phạm vi: `collector/agent.py`, `app/api/routes_collectors.py`, `app/data/pipeline.py` (phần agent), `app/data/registry.py`, trang `frontend/src/app/collectors/`.
> Soạn 08/11/2026. Triển khai xong 08/11/2026 (xem "Nhật ký thực hiện").

## 1. Hiện trạng (đọc từ code)

Luồng: agent poll mỗi 15 s → `POST /api/collectors/heartbeat` → đọc nguồn (journald / file / Windows Security) → chia lô 200 → `POST /api/collectors/batch` → server dùng mapping đã duyệt → `pipeline.ingest(replace_partitions=False)` → ClickHouse. Checkpoint lưu ở `~/.aes-collector/state.json`.

## 2. Vấn đề, xếp theo mức nghiêm trọng

### A. Mất dữ liệu / sai dữ liệu (làm trước)

| # | Vấn đề | Chỗ | Hệ quả |
|---|---|---|---|
| A1 | Windows: `Get-WinEvent -MaxEvents 500` trả **mới nhất trước**; checkpoint đặt = `max(RecordId)`. Nếu tồn đọng >500 sự kiện thì 500 cái mới nhất được gửi và checkpoint nhảy qua toàn bộ cái cũ. | `agent.py` `windows_events` | **Mất vĩnh viễn** log cũ sau lúc agent tắt/mất mạng hoặc lần chạy đầu. Chắc chắn (hành vi mặc định của Get-WinEvent). |
| A2 | Linux journald: lần đầu không có cursor, `-n 1000` lấy 1000 dòng **cuối của toàn journal** (mọi dịch vụ), rồi mới lọc sshd → thường còn rất ít sshd. Ngoài ra lọc sshd ở phía Python nên phải đọc cả journal. Với cursor, cần **kiểm chứng** `-n` kết hợp `--after-cursor` lấy 1000 dòng đầu hay cuối sau cursor. | `linux_events` | Mất backlog; nếu `-n` lấy đuôi thì mất cả giữa chừng. |
| A3 | Gửi lại lô không dedupe: `routes_collectors.ingest_batch` không bật `skip_existing`. Lỗi giữa chừng (lô 2/3 thất bại) → state không tiến → lần sau gửi lại lô 1 → **nhân đôi**. Đây đúng là mục "nợ" trong `plan_ingestion.md`. | `ingest_batch`, vòng `main` | Đếm sai, MV `gold_*` cộng dồn trùng. |
| A4 | `event_id` có hậu tố `#n` theo thứ tự xuất hiện *trong một lần gọi* (`_seen_ids`). Hai sự kiện giống hệt nằm khác lô khi gửi lại có thể ra mã khác → dedupe theo `event_id` không bắt được. | `engine._event_id` | Trùng còn sót khi lô bị cắt khác chỗ. Cần chấp nhận/giảm thiểu (xem B2). |
| A5 | File mode: dòng cuối chưa có `\n` (agent đọc đúng lúc ghi dở) vẫn bị tiêu thụ → dòng bị cắt đôi, nửa sau thành dòng "mồ côi". Log xoay vòng bằng **đổi tên** (inode đổi) → bỏ luôn phần đuôi file cũ chưa đọc. | `linux_events` (file) | Mất / hỏng một số dòng quanh lúc xoay log. |
| A6 | Năm của `syslog_bsd`: server dùng `datetime.now().year` lúc nhận. Dòng "Dec 31" gửi sau 0h 1/1 → gắn sang **năm sau (tương lai)**. Múi giờ: agent đổi sang giờ local rồi server gắn `UTC`. | `routes_collectors`, `engine` (`syslog_bsd`) | Mốc thời gian lệch (đến cả múi giờ) → sai mọi truy vấn theo thời gian, sai phân vùng tháng. |

### B. Vận hành / quan sát được

| # | Vấn đề | Chỗ |
|---|---|---|
| B1 | **Lỗi bị xoá ngay**: `heartbeat` đặt `last_error=''` mỗi 15 s, nên lỗi ingest (500) do `ingest_batch` ghi chỉ tồn tại ≤15 s. Lỗi phía agent (journalctl hỏng, PowerShell lỗi) **không bao giờ lên server**. Giao diện gần như không thấy lỗi. |
| B2 | Heartbeat cũng ép `status='active'` → collector đang `paused` bị bật lại; `_collector()` chỉ chặn `disabled`. Cột `silent` có trong CHECK nhưng không ai đặt. |
| B3 | **Mỗi lô 200 dòng = 1 `ingest_job` + 1 `ensure_source/ensure_rule` + 1 insert ClickHouse + 1 `invalidate_now_cache`**. Mỗi collector ≈ 5.800 job/ngày, và nhiều part nhỏ trong ClickHouse (nguy cơ "too many parts"). |
| B4 | Mỗi request parse lại YAML + biên dịch lại regex (`yaml.safe_load` + `MappingRule` + `map_rows`). |
| B5 | `_collector()` JOIN `mapping_rules ... status='approved'` không `ORDER BY version` → nếu có >1 bản duyệt, lấy bản nào là ngẫu nhiên. |
| B6 | Không có điểm cuối **thu hồi / xoay token / tạm dừng**; cấp lại (`provision` cùng `collector_key`) âm thầm vô hiệu agent cũ. README gọi token là "one-time" nhưng không có cơ chế hết hạn. |
| B7 | Online/offline chỉ tính lúc gọi `GET /api/collectors`; không có cảnh báo "nguồn log im lặng" dù `docs/ingestion_module.md` coi đó là lợi ích chính. |
| B8 | Kiểu `events` khác định dạng mapping (str vs dict) → ném exception thành 500 thay vì 4xx. Hằng số `aes-agent/0.1`, `0.1.0` cứng, `agent_version` gửi lên không được ghi vào dòng sự kiện. |

### C. Chất lượng agent

- C1. Không có logging thật (chỉ `print`), không xử lý SIGTERM (có thể chết giữa lô), không backoff khi lỗi (cứ 15 s thử lại đều đặn, kể cả khi 401 vĩnh viễn).
- C2. Cấu hình đọc ở mức import (`os.environ[...]` → `KeyError` khó hiểu); `BATCH_SIZE` cứng; không có `--once` / `--dry-run` để thử.
- C3. Windows: mỗi chu kỳ khởi động một tiến trình PowerShell; chỉ 3 EventID (4624/4625/4634); không có service wrapper. Linux: chưa có unit systemd mẫu.
- C4. Hai đường HTTP (`post()` tạo kết nối mới cho heartbeat, `client` giữ kết nối cho batch).
- C5. **Không có test nào** cho agent hay `routes_collectors` (chỉ có dọn dẹp bảng trong `test_ingest_api.py`).

## 3. Đề xuất, theo giai đoạn

### Giai đoạn 1 — Đúng đắn (A1–A6), ưu tiên cao nhất

1. **Server dedupe**: `ingest_batch` truyền `skip_existing=True` (đã có sẵn trong `pipeline.ingest`). Chi phí: 1 truy vấn `event_id IN (...)` mỗi lô — chấp nhận được; để ý race khi hai agent cùng `collector_key` (ngoài phạm vi).
2. **Windows**: lấy theo thứ tự tăng dần (`-Oldest`, hoặc sắp theo `RecordId`) rồi mới cắt 500, và checkpoint = `RecordId` **lớn nhất trong các bản đã gửi thành công**; lặp tới khi hết tồn đọng trong một chu kỳ.
3. **Linux journald**: thêm `-t sshd` / `_COMM=sshd` để lọc ở journald; lần đầu dùng `--since` có giới hạn cấu hình được (`AES_BACKFILL_HOURS`, mặc định 24 h) thay vì `-n`; đọc theo cursor với `--lines=all` + tự cắt 1000 dòng **đầu tiên sau cursor**. Viết test kiểm chứng hành vi `-n` + `--after-cursor` trước khi chốt.
4. **File mode**: chỉ tiêu thụ tới `\n` cuối cùng (giữ phần dở dang cho lần sau); lưu `(inode, offset)`; khi inode đổi thì đọc nốt file cũ (nếu còn mở được qua tên `.1`) rồi chuyển sang file mới.
5. **Thời gian**: agent gửi dòng kèm **timestamp ISO 8601 UTC** thay vì chuỗi syslog không năm. Cách ít đụng chạm nhất: với journald, gửi dạng bản ghi dict (`__REALTIME_TIMESTAMP` → ISO) và thêm mẫu/`parse: iso8601` trong `sshd_auth`; với file mode, gửi kèm `year_hint`+`tz` theo mtime của dòng/khi đọc. *Cần quyết định* (mục 5).
6. **Gửi theo lô có `batch_id`** (UUID sinh từ `(collector, checkpoint cũ → mới)`): server từ chối/nhận idempotent nếu đã thấy. Cùng với `skip_existing` tạo hai lớp bảo vệ; agent chỉ ghi state **sau mỗi lô thành công** (không đợi hết mọi lô) để không gửi lại lô đã nhận.

### Giai đoạn 2 — Quan sát được & điều khiển (B1, B2, B5–B8)

1. Tách `last_error` khỏi heartbeat: heartbeat **không** xoá lỗi; xoá khi một lô thành công. Agent báo lỗi cục bộ qua trường `error` trong heartbeat (cắt 500 ký tự). Thêm cột `last_error_at`.
2. `status`: heartbeat không ghi đè `paused`; `_collector()` từ chối `paused` bằng 403 kèm lý do; thêm `POST /api/collectors/{id}/pause|resume|revoke|rotate-token` (chỉ admin, theo tenant).
3. Đặt `silent` bằng tác vụ định kỳ hoặc tính ở truy vấn (`last_seen_at < now() - 3×interval`) và hiện rõ trên trang `/collectors` kèm "lần cuối thấy sự kiện".
4. `_collector()` chọn bản duyệt mới nhất (`ORDER BY m.version DESC LIMIT 1`); kiểm kiểu `events` theo `rule.parse.format` → 422 có thông điệp rõ.
5. Ghi `agent_version` thật vào `agent_id` của sự kiện.

### Giai đoạn 3 — Hiệu năng (B3, B4)

1. Cache `MappingRule` đã parse theo `(collector_id, rule_id)` trong bộ nhớ tiến trình (làm mới khi `mapping_rules` đổi).
2. Giảm ghi job: tăng `BATCH_SIZE` (500–1000) và **gộp**: chỉ tạo `ingest_job` khi lô có lỗi/unparsed hoặc mỗi N phút một bản tổng hợp; hoặc thêm cờ `log_job=False` cho đường agent. Kiểm số part ClickHouse trước/sau.
3. `invalidate_now_cache` chỉ gọi khi có hàng mới (đã đúng) và giới hạn tần suất.

### Giai đoạn 4 — Agent bền & dễ cài (C1–C4)

1. Dùng `logging`, xử lý SIGTERM/SIGINT (ghi state rồi thoát), backoff luỹ thừa có jitter (15 s → 5 phút), dừng hẳn khi 401/403 kéo dài và báo lỗi rõ ràng.
2. `argparse`: `--once`, `--dry-run`, `--batch-size`, `--config`; kiểm tra cấu hình sớm với thông báo dễ hiểu.
3. Một `httpx.Client` dùng chung; gzip body khi lô lớn.
4. Đóng gói: `collector/aes-collector.service` (systemd), script cài Windows (Task Scheduler hoặc NSSM), cập nhật `collector/README.md`.

### Giai đoạn 5 — Kiểm thử

Test (ClickHouse/Postgres giả như `tests/test_ingest_modes.py`):
- `tests/test_collector_api.py`: token sai/thu hồi/paused; gửi cùng lô hai lần → số hàng không đổi; kiểu `events` sai → 422; heartbeat không xoá lỗi; chọn đúng bản mapping mới nhất.
- `tests/test_collector_agent.py`: tách logic đọc nguồn thành hàm thuần (nhận dòng/ cursor, trả lô + checkpoint) để test: cắt dòng dở, xoay file, backlog >500 Windows (giả `Get-WinEvent` bằng dữ liệu cố định), `Dec 31 → Jan 1`.
- E2E thủ công khi Docker bật: chạy agent với `datasets/raw/linux-auth/sample_auth.log`, kill giữa chừng, chạy lại, so `count()` với `uniqExact(event_id)`.

## 4. Thứ tự làm & ước lượng

| Thứ tự | Việc | Công |
|---|---|---|
| 1 | `skip_existing=True` + test gửi lại lô (A3) | nhỏ (~0,5 ngày) |
| 2 | Sửa Windows backlog (A1) + journald (A2) + file mode (A5) | vừa (~1,5 ngày) |
| 3 | Thời gian/năm/múi giờ (A6) | vừa (~1 ngày, cần quyết định) |
| 4 | `last_error`, `paused`, bản mapping mới nhất (B1, B2, B5) | nhỏ (~1 ngày) |
| 5 | Thu hồi/xoay token + giao diện trạng thái (B6, B7) | vừa (~1,5 ngày) |
| 6 | Hiệu năng (B3, B4) | vừa (~1 ngày, đo trước/sau) |
| 7 | Agent bền, đóng gói (C) | vừa (~1,5 ngày) |

Mục 1–3 nên gộp thành một PR đầu ("collector không mất/trùng dữ liệu").

## 5. Quyết định đã chốt (08/11/2026)

1. **Timestamp**: agent chuẩn hoá sang ISO 8601 UTC trước khi gửi, giữ chuỗi gốc (`aes_raw_ts` → `extra_fields["sshd.raw_ts"]`). Mapping `sshd_auth` lên **v2**, nhận cả ISO lẫn syslog BSD cũ.
2. **Backfill**: 24h (mặc định) / 7d / 30d / all / custom; chốt ở lần chạy đầu; có checkpoint + dedupe.
3. **Ingest job**: mỗi lần gọi ingest = một job (theo nguồn/lần chạy), không theo bản ghi.
4. **Nguồn**: chỉ `sshd_auth` đợt này, thiết kế mở rộng qua registry `SOURCES` (sudo, auditd, EventID khác thêm sau).

## 6. Ngoài phạm vi

- Củng cố nguồn Windows `winsec_logon` (chỉ sửa `-Oldest` vì lỗi chắc chắn; chưa kiểm thử trên Windows).
- 4 test hỏng có sẵn (đăng nhập, phạm vi kỹ thuật) và lỗi CORS cổng 3000 / `AUTH_FRONTEND_URL` trong `docker-compose.yml` — việc của nhóm đăng nhập.
- Thêm loại nguồn mới, mTLS, ký gói agent.

## Nhật ký thực hiện

### 08/11/2026 — giai đoạn 1–5 (phạm vi `sshd_auth`)
- **A1** Windows: thêm `-Oldest` (không kiểm thử được ở đây). **A2** journald: bỏ `-n`, đọc N bản ghi *đầu* sau cursor bằng cách dừng tiến trình khi đủ, lọc `-t sshd -t ssh`; `--since` chỉ khi chưa có cursor (hai tuỳ chọn không đi chung được), `until` lọc ở Python. **A3** `skip_existing=True` ở `/batch`. **A5** file mode: chỉ nhận dòng đủ `\n`, theo dõi xoay log (`auth.log.1`) và cắt ngắn. **A6** agent đổi giờ địa phương → UTC, suy năm không sinh ngày tương lai.
- **A4** (`#n` của `event_id` theo thứ tự trong lô) *chưa đổi*: giảm thiểu bằng lô cố định theo checkpoint nên gửi lại ra đúng lô cũ; rủi ro còn lại chỉ với sự kiện giống hệt nhau nằm khác lô.
- **B1/B2** heartbeat không xoá `last_error`/không bật lại `paused`; lỗi chỉ xoá khi có lô thành công; agent báo lỗi cục bộ lên heartbeat. **B5** không phải lỗi: chỉ mục duy nhất đảm bảo mỗi nguồn có đúng một mapping `approved`; vẫn thêm `ORDER BY version DESC`. **B6** thêm `pause|resume|revoke|rotate-token`. **B8** kiểm kiểu `events` (422), ghi `agent_version` thật vào `agent_id`. Migration `007_collector_runtime.sql` (`last_error_at`, `last_batch_at`).
- **B3/B4** lô 1000 dòng, một `ingest_job` mỗi lần gọi, cache mapping đã parse (`lru_cache`).
- **C** agent viết lại: `logging`, backoff + jitter, SIGTERM, `--once/--dry-run`, state ghi nguyên tử + fsync, unit systemd.
- Server từ chối (409) mapping `sshd_auth` < v2: tenant cần nạp lại mẫu nguồn và duyệt bản mới trước khi cấp/dùng collector.
- Test: `tests/test_collector_agent.py` (14), `tests/test_collector_api.py` (6) đều đạt; toàn bộ 253 đạt, còn đúng 4 test hỏng có sẵn.
- **Còn nợ**: trang `/collectors` chưa có nút pause/revoke/rotate và `SUPPORTED` còn hai nguồn cũ (làm sau, theo yêu cầu: chức năng trước, frontend sau); kiểm thử custom range trên dữ liệu thật; Windows chưa kiểm.

### 08/11/2026 — kiểm thử thật (Docker: Postgres + ClickHouse + backend)
- Migration 001–007 áp dụng đạt. Cấp collector qua `provision()` (API chặn bởi đăng nhập Google nên gọi hàm trực tiếp).
- **Lỗi tìm ra và đã sửa**: kiểm tra phiên bản mapping dùng `mapping_rules.version` (số hàng trong DB) thay vì `version:` trong YAML → đổi sang đọc từ YAML đã parse.
- **File mode, `sample_auth.log` (133 dòng, lô 50)**: 133 sự kiện, `count()` = `uniqExact(event_id)` = 133; giờ lưu đúng UTC (`Mar 7 03:12:41` giờ máy +07 → `2026-03-06 20:12:41`), `sshd.raw_ts` giữ chuỗi gốc, `agent_id=aes-agent/0.2.0`, `event_raw` đủ 133.
- **Chết trước khi ghi checkpoint** (xoá `state.json`, chạy lại): 3 lô báo "trùng 50/50/33", số hàng không đổi; mỗi lô một `ingest_job` (6 job cho 2 lần chạy, tên chứa `run=`/`batch=`).
- **Chạy liên tục**: dòng mới được gửi; dòng ghi dở không bị đọc cho đến khi có `\n`; xoay log (`mv auth.log auth.log.1`) đọc nốt dòng cuối file cũ rồi sang file mới, không mất/không trùng; SIGTERM thoát sạch (mã 0).
- **Điều khiển**: heartbeat báo lỗi lên server; heartbeat thường không xoá lỗi; lô thành công xoá lỗi; `paused` → 403; `resume` → 200; `rotate-token` làm token cũ 401; `revoke` → agent thoát mã 2; tenant khác pause → 404.
- **journald thật** (`logger -t sshd`): xác nhận `limit=2` sau cursor lấy 2 bản ghi **đầu** (jd1, jd2) chứ không phải đuôi; `-t sshd` loại bỏ log của `cron`; backfill 24h → 6 dòng, thêm 1 dòng → gửi đúng 1, lần chạy kế tiếp không gửi gì thừa.
- Còn lại là 4 test hỏng có sẵn; 253 đạt.

### 08/11/2026 — nguồn Windows `winsec_logon`
- Viết lại `collector/windows.py`: `-Oldest`; backfill theo `TimeCreated` (XPath) ở lần đầu, `until` lọc ở Python; **không còn nuốt lỗi** (`-ErrorAction Stop`, chỉ bỏ qua "không có sự kiện") nên thiếu quyền đọc Security log báo lỗi rõ; UTF-8 hai chiều; agent đặt stdout/stderr UTF-8 (console Windows). Test giả lập PowerShell: `tests/test_collector_agent.py` (+1).
- Mapping `winsec_logon` kiểm với sự kiện dạng thật (IP `-`/`::1`, port `-`, 7 chữ số thập phân giây): 3/3 dòng, parse_rate 1.0.
- Seed mapping `winsec_logon` cho tenant `acme`. **Chưa chạy thật trên Windows.**

### 08/11/2026 — chạy thật trên Windows: 2 lỗi mapping và cách sửa
- Chạy thật: 136 sự kiện, không trùng/không mất/không lỗi; 2 lần đăng nhập sai (4625) vào đúng sau ~4 s.
- **Lỗi 1**: Windows ghi `SubStatus` chữ thường (`0xc0000380`), bảng tra chỉ có chữ hoa → `auth_failure_reason` luôn rỗng trên log thật. Sửa: thêm khóa chữ thường. (`0xc0000380` có thể là sai PIN Windows Hello — chưa map vì chưa chắc.)
- **Lỗi 2**: `TargetUserName="-"` (màn hình khóa) bị đếm là một tài khoản. Sửa: transform mới `null_dash` ("-" → rỗng) cho `user_name`, `user_domain`, `auth_package`, `process_name`.
- Mapping `winsec_logon` lên v2, đã nạp cho tenant `acme` và làm mới mẫu dựng sẵn. Test: `tests/test_collector_api.py` (+1). Sự kiện cũ (136) vẫn mang giá trị cũ cho tới khi nạp lại.

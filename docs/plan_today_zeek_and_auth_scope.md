# Kế hoạch hôm nay: collector Zeek và rà phạm vi authentication

## Bối cảnh hiện tại

- Collector hiện gửi log đăng nhập Windows Security và Linux SSH; giao thức đọc, checkpoint, retry và ingest đã dùng chung.
- API collector hiện chỉ chấp nhận `sshd_auth` và `winsec_logon`.
- Pipeline đã có parser TSV hiểu header `#fields` của Zeek, nhưng chưa có source collector Zeek.
- Đã có mapping mẫu Zeek JSON cho `conn`, `dns`, `http`; Zeek mặc định thường xuất TSV. MVP này chọn `conn.log` TSV để không yêu cầu đổi cấu hình Zeek.
- Mapping của một collector phải được tạo và duyệt cho tenant trước khi agent enroll. Collector gửi bản ghi theo đúng mapping đã duyệt.

## Task 1 — Thu log network bằng Zeek

### Mục tiêu MVP

Đọc Zeek `conn.log` dạng TSV trên Linux, gửi liên tục qua collector hiện tại và chuẩn hóa thành sự kiện `network`. Dữ liệu conn có IP/cổng hai đầu, protocol, trạng thái kết nối và thời gian để phục vụ use case port scan (T1046).

### Phạm vi triển khai

1. Thêm source `zeek_conn` vào agent và API collector; chỉ hỗ trợ trên Linux.
2. Thêm mapping `zeek_conn` dạng TSV, ánh xạ timestamp, địa chỉ/cổng nguồn-đích, transport, trạng thái, duration, bytes/packets và giữ trường còn lại trong `extra_fields`.
3. Collector theo dõi một file `conn.log`, giữ inode/offset/header trong checkpoint, xử lý log append và rotation, không gửi lại các dòng đã xác nhận.
4. Cấu hình đường dẫn bằng `AES_ZEEK_LOG_FILE`/`--zeek-log-file`; đường dẫn mặc định là `/opt/zeek/logs/current/conn.log`.
5. Thêm lựa chọn Zeek ở trang Thu log liên tục, lệnh cài Linux riêng và chỉ dẫn quyền đọc file. Cần có mapping `zeek_conn` được duyệt trước khi enroll.
6. Ghi hướng dẫn cài/chạy thử bằng `--dry-run --once`, kiểm tra log mẫu `conn.log`, sau đó xác nhận batch đi qua API và xuất hiện dưới category `network`.

### Tiêu chí nghiệm thu

- Enroll được source `zeek_conn` khi tenant đã duyệt mapping; API từ chối source không được hỗ trợ hoặc mapping chưa sẵn sàng với lỗi dễ hiểu.
- Agent đọc được Zeek TSV có header `#fields`; giá trị Zeek `-`/`(empty)` được xử lý là rỗng ở pipeline.
- Sự kiện được ingest với category `network`, timestamp và các trường IP/cổng/protocol/state đúng.
- Lần chạy sau chỉ đọc phần mới; restart và đổi inode khi log rotate không làm lặp dữ liệu đã gửi.
- Có thể chọn Zeek trong UI, chỉnh đường dẫn log và nhận hướng dẫn nếu service user chưa có quyền đọc.

### Ngoài MVP

Chưa thu `dns.log`, `http.log`, `ssl.log` hay Zeek JSON; chưa thêm rule phát hiện scan. MVP chỉ bảo đảm dữ liệu `conn.log` đủ trường để các bước detection dùng sau.

## Task 2 — Rà phạm vi log authentication của Windows/Linux

### Mục tiêu

Phân loại log collector nhận được thành: thuộc authentication, ngoài phạm vi, hoặc chưa parse được; thống nhất chính sách trước khi sửa mapping.

### Các bước

1. Thu mẫu thực tế Windows và Linux, ghi nhận event ID/pattern và số lượng theo từng loại.
2. Đối chiếu Windows 4624/4625/4634 và Linux SSH: failed/success, session open/close, disconnect, daemon noise và log không khớp.
3. Đưa ra breakdown theo source, event category/action/outcome, parsed/unparsed/duplicate; che dữ liệu nhạy cảm trong ví dụ.
4. Chốt loại log nào được tính thuộc authentication; sau đó mới cập nhật mapping và API/UI breakdown.

### Tiêu chí nghiệm thu

- Có bảng breakdown kiểm chứng được với log thu thật.
- Mỗi loại log có quyết định rõ: authentication, ngoài phạm vi, hoặc cần xem lại.
- Tỷ lệ parse và các mẫu unparsed được xem lại; không lặng lẽ bỏ log.

## Thứ tự thực hiện

1. Hoàn thiện luồng Zeek `conn.log` từ cấu hình đến ingest.
2. Đối chiếu dữ liệu Zeek với mẫu port scan và xác nhận trường network.
3. Rà log thật Windows/Linux và chốt phạm vi authentication.
4. Triển khai breakdown cho task 2 sau khi thống nhất phân loại.


## Cập nhật triển khai

- Task 1 đã có source collector Zeek cho conn.log TSV, mapping network, lựa chọn cài trên UI và smoke test với fixture Zeek trong repository.
- Task 2 hiện có breakdown all-time từ sự kiện chuẩn hóa và breakdown theo batch gần nhất. Nhóm chi tiết theo category, action, outcome, Windows Event ID và lý do xác thực; unparsed và duplicate được theo dõi riêng theo batch.
- Breakdown dùng chính sách auth_core_v1. Ví dụ log SSH có category authentication và action=session được giữ ở nhóm ngữ cảnh phiên, không tính là kết quả xác thực cốt lõi.
- Migration database/postgres/016_ingest_event_breakdown.sql đã được áp dụng để lưu breakdown batch. Batch lịch sử cũ không có snapshot sẽ được ghi chú trong giao diện; tổng all-time được tính trực tiếp từ dữ liệu đã lưu trong ClickHouse.


### Quy ước breakdown authentication

- Authentication cốt lõi: category authentication, action không phải logoff/session, và outcome là success hoặc failure.
- Ngữ cảnh phiên/auth: category authentication nhưng là logoff, session, hoặc không có outcome. Các dòng này được giữ để điều tra, nhưng không tính như kết quả xác thực cốt lõi.
- Ngoài authentication: category khác authentication.
- Chưa phân loại: category rỗng; unparsed được đếm riêng.
- Quy ước này làm rõ 139 Event ID 4634 trong dữ liệu Windows thực tế là logoff/ngữ cảnh phiên, không phải một lần xác thực thành công/thất bại.


### Kết quả Task 2 và giới hạn dữ liệu kiểm chứng

- API breakdown hiện trả cả tổng hợp all-time từ bảng sự kiện đã chuẩn hóa của đúng tenant/collector và 20 batch gần nhất. Tổng all-time được nhóm theo category/action/outcome/event code/failure reason; query trả số đếm, không trả raw payload.
- UI phân biệt tổng log đã lưu với breakdown từng batch. Batch lịch sử chưa có snapshot breakdown sẽ được đánh dấu rõ, không hiển thị các số 0 giả.
- Áp dụng chính sách auth_core_v1: authentication có outcome success/failure và không phải logoff/session là auth cốt lõi; logoff/session/thiếu outcome trong category authentication được giữ riêng làm ngữ cảnh.
- Dữ liệu Windows Security thực tế hiện có 3.173 sự kiện đã lưu: 3.033 Event ID 4624 (logon thành công), 1 Event ID 4625 (logon thất bại), 139 Event ID 4634 (logoff/ngữ cảnh phiên). Collector đã parse 3.165 dòng qua 65 batch; số này là tổng nhận mới theo batch và có thể khác số bản ghi hiện còn trong ClickHouse do nạp lại/khử trùng.
- Linux SSH hiện chưa có collector thật được đăng ký để đối chiếu online. Fixture parser đã đọc 133/133 dòng; đây chỉ là kiểm tra mapping, chưa thay thế xác minh trên log trả về từ collector Linux.
- Chưa thể kết luận tỷ lệ parse của log Linux trong môi trường người dùng cho tới khi có collector Linux gửi batch thật. Các dòng unparsed vẫn được hiển thị riêng theo batch.

### Bổ sung hoàn thiện Task 1 & Task 2 (đã rà soát và xử lý)

- **Chạy song song SSH và Zeek trên cùng máy Linux:** `collector/install/install.sh` đã tách dịch vụ systemd, file env và thư mục state cho `zeek_conn` (`aes-collector-zeek`, `/etc/aes-collector/zeek_conn.env`, `/var/lib/aes-collector-zeek`) để không ghi đè `sshd_auth` (`aes-collector`). Lệnh gỡ trên UI (`frontend/src/app/collectors/page.jsx`) cũng truyền `--source zeek_conn` khi gỡ máy Zeek.
- **Tham số CLI `--zeek-log-file`:** Đã bổ sung vào `collector/agent.py` (ưu tiên CLI > `AES_ZEEK_LOG_FILE` > mặc định `/opt/zeek/logs/current/conn.log`), khớp yêu cầu mục 4 của Task 1.
- **Chịu lỗi tạm vắng file khi rotate:** `collector/zeek.py` không ném `FileNotFoundError` nếu file `conn.log` tạm thời vắng trong lúc xoay vòng khi đã có `zeek_inode` trong checkpoint (file chưa từng tồn tại vẫn báo lỗi rõ).
- **Breakdown cho batch bị chặn chất lượng / chạy thử:** `app/data/pipeline.py` đã lưu `event_breakdown` cả ở nhánh `blocking` và `dry_run`, không bị trống snapshot khi batch lỗi.
- **Unit test tự động:** Đã bổ sung `tests/test_zeek_and_breakdown.py` kiểm tra `ZeekConnSource` (incremental, bỏ dòng dở dang, rotate `.1`, tạm vắng file), `--zeek-log-file`, mapping `zeek_conn.yaml` với mẫu port scan (`S0`/`REJ`, `-`/`(empty)`), `classify_event_scope`, `_event_breakdown` và API `GET /api/collectors/{id}/batches`.
- **Điểm cần xác minh thực tế (môi trường thật):**
  - Chạy collector Linux SSH thật để chốt tỷ lệ `unparsed`/daemon noise trên log thật.
  - Chạy collector Zeek trên máy Linux có Zeek thật kèm bài test port scan (T1046) và xác nhận truy vấn trên ClickHouse/AI.

---

## Task 3 — Collector log network cho Windows (đảm bảo thu đủ Linux và Windows)

### Mục tiêu

Hoàn thiện năng lực thu thập sự kiện `network` trên **Windows** song song với `zeek_conn` trên **Linux**, đảm bảo toàn bộ hạ tầng hỗn hợp Windows + Linux đều gửi được dữ liệu kết nối mạng về cùng schema chuẩn hoá (`event_category = network`) để phục vụ phát hiện quét cổng (T1046), kết nối bất thường và điều tra AI thống nhất.

### Kiến trúc & lựa chọn nguồn log Windows

| Phương án | Nguồn log Windows | Ưu điểm | Hạn chế | Vai trò đề xuất |
|---|---|---|---|---|
| **A. WFP Security (`5156` / `5157`)** | Windows Security Log — Filtering Platform Connection (`5156` Allow, `5157` Drop/Block) | Có sẵn trên mọi Windows; dùng chung `Get-WinEvent` + checkpoint `RecordId` + quyền `SYSTEM` với `winsec_logon`; có sẵn IP/port 2 đầu, protocol, hướng kết nối, tên tiến trình (`Application`) | Cần bật audit policy (`Filtering Platform Connection`); volume lớn nếu không lọc loopback/multicast | **MVP chính (Phase 1)** |
| **B. Windows Firewall (`pfirewall.log`)** | File log W3C của Windows Defender Firewall | Có sẵn, nhẹ, dễ đọc theo byte offset | Mặc định tắt; thiếu tên tiến trình; cần bật logging qua `netsh` | Dự phòng nếu chính sách không cho bật audit 5156/5157 |
| **C. Sysmon (`Event ID 3` / `22`)** | `Microsoft-Windows-Sysmon/Operational` (`NetworkConnect`, `DNSEvent`) | Giàu ngữ cảnh nhất (process, user, DNS query, hash) | Phải cài thêm Sysmon trên endpoint Windows | **Mở rộng (Phase 2)** |

### Phạm vi triển khai (MVP — `win_network` từ WFP `5156`/`5157`)

1. **Collector Windows Network (`collector/win_network.py` hoặc mở rộng `collector/windows.py`):**
   - Thêm source `win_network` (`supported()` chỉ chạy trên Windows `os.name == "nt"`).
   - Đọc Windows Security Event ID `5156` (allowed) và `5157` (blocked) bằng `Get-WinEvent -Oldest`, checkpoint theo `RecordId` riêng biệt, hỗ trợ `backfill` (`24h`/`7d`/custom) tương tự `winsec_logon`.
   - Hỗ trợ bộ lọc giảm nhiễu cấu hình được (mặc định bỏ loopback `127.0.0.1` / `::1` khi bật cờ lọc để tránh tràn volume, nhưng vẫn cho phép tắt bộ lọc khi cần).
2. **Mapping & API backend:**
   - Tạo `mappings/sources/win_network.yaml` ánh xạ về cùng chuẩn `network` như `zeek_conn`:
     - `event_kind: flow`, `event_category: network`, `event_action: conn`
     - `event_outcome`: `success` (`5156`) / `failure` (`5157`)
     - `source_ip`, `source_port`, `destination_ip`, `destination_port`, `network_transport` (map protocol number `6`→`tcp`, `17`→`udp`, `1`→`icmp`), `network_direction` (`%%14592`→`inbound`, `%%14593`→`outbound`), `process_name` (`Application`), `event_code` (`5156`/`5157`), và phần còn lại vào `extra_fields` (`win_network.*`).
   - Đăng ký `win_network` vào `SOURCES` (`collector/agent.py`), `SUPPORTED` & `MIN_RULE_VERSION` (`app/api/routes_collectors.py`), và `app/data/seed_templates.py`.
3. **Script cài đặt Windows (`collector/install/install.ps1`):**
   - Thêm tham số `-Source winsec_logon | win_network` (mặc định `winsec_logon` để tương thích ngược).
   - Tách Scheduled Task, file cấu hình và thư mục state theo source để **một máy Windows chạy song song được cả `winsec_logon` và `win_network`**:
     - `winsec_logon`: task `AES Collector`, env `C:\ProgramData\AESCollector\collector.env`, state `...\state`
     - `win_network`: task `AES Collector Network`, env `C:\ProgramData\AESCollector\win_network.env`, state `...\state-network`
   - Hỗ trợ `-Uninstall -Source win_network` chỉ gỡ task network mà không ảnh hưởng task đăng nhập.
   - Kiểm tra trạng thái audit policy `Filtering Platform Connection` khi cài và in hướng dẫn bật nếu chưa kích hoạt (`auditpol /set /subcategory:"Filtering Platform Connection" /success:enable /failure:enable`).
4. **Giao diện người dùng (`/collectors`) & Tài liệu:**
   - Thêm lựa chọn **Windows (Network)** trong mục **Thêm máy**, sinh lệnh PowerShell có `-Source win_network`.
   - Cập nhật `GuideModal` hướng dẫn từng bước bật audit policy + chạy PowerShell Admin + kiểm tra log.
   - Cập nhật lệnh gỡ máy (`uninstallCommand`) và câu hỏi gợi ý AI (`askAiHref`) cho `win_network`.
   - Cập nhật `collector/README.md` cho phần Windows Network.
5. **Kiểm thử & nghiệm thu:**
   - Unit test cho `win_network` reader (mock `Get-WinEvent`, `RecordId` checkpoint, lọc nhiễu), `mappings/sources/win_network.yaml` (cả `5156` và `5157`, map protocol & direction), và `auth_core_v1` breakdown (`outside_authentication`).
   - Kiểm thử thực tế trên máy Windows: bật audit policy, chạy `--dry-run --once`, cài dịch vụ song song với `winsec_logon`, tạo kết nối TCP/UDP và port scan thử nghiệm, xác nhận sự kiện vào ClickHouse dưới `event_category = network`.

### Tiêu chí nghiệm thu Task 3

- Một máy Windows có thể chạy **đồng thời** `winsec_logon` (auth) và `win_network` (network) mà không xung đột task, cấu hình hay checkpoint.
- Sự kiện `5156`/`5157` từ Windows và `conn.log` từ Linux Zeek cùng chuẩn hoá về `event_category = network` với đầy đủ `source_ip`, `source_port`, `destination_ip`, `destination_port`, `network_transport`, phục vụ truy vấn AI và phát hiện port scan (T1046) đồng nhất trên cả 2 hệ điều hành.
- Có hướng dẫn bật audit policy và cảnh báo rõ trên UI/CLI nếu máy Windows chưa bật ghi log `5156`/`5157`.

### Cập nhật triển khai Task 3

- Đã triển khai nguồn `win_network` (`collector/win_network.py`) đọc Windows Security Event ID `5156` (allowed) và `5157` (blocked) theo checkpoint `RecordId`, hỗ trợ lọc nhiễu loopback mặc định (`AES_WIN_NET_SKIP_LOOPBACK=1`).
- Đã thêm mapping `mappings/sources/win_network.yaml` ánh xạ về cùng chuẩn `event_category = network`, `event_kind = flow`, `event_action = conn`, kèm `network_transport`, `network_direction`, `network_connection_state`, `process_name`, `process_pid`.
- Đã đăng ký `win_network` trong `collector/agent.py`, `app/api/routes_collectors.py` (`SUPPORTED`, `MIN_RULE_VERSION`) và `app/data/seed_templates.py`.
- Đã nâng cấp `collector/install/install.ps1` hỗ trợ `-Source winsec_logon | win_network` với Scheduled Task, file env và state riêng (`AES Collector` vs `AES Collector Network`) để chạy song song trên cùng máy Windows, kèm kiểm tra audit policy bằng GUID `{0CCE9226-69AE-11D9-BED3-505054503030}`.
- Đã cập nhật UI `/collectors` (`frontend/src/app/collectors/page.jsx`) thêm mục **Windows (Network)**, hướng dẫn từng bước và lệnh gỡ riêng theo source, cùng unit test `tests/test_win_network.py`.

### Xác minh thực tế đủ 4 collector & lưu ý triển khai cho cả team

- **Kết quả kiểm chứng end-to-end (Windows + Linux, Auth + Network):**
  - **Windows Auth (`winsec_logon`):** Đang chạy (`AES Collector`), đã xác minh breakdown `auth_core_v1`.
  - **Windows Network (`win_network`):** Đang chạy song song (`AES Collector Network`), thu `5156`/`5157` về `event_category = network` (>7.100 sự kiện thật).
  - **Linux Auth (`sshd_auth`):** Đã xác minh trên collector Linux thật (WSL2 Ubuntu 24.04, `aes-collector`) với kịch bản đăng nhập đúng + 5 lượt đăng nhập sai (`demo_attacker`, `admin_test`, `pureltbinh`): gửi **10/10 sự kiện thật, `unparsed = 0` (parse 100%)**, tách đúng 4 auth cốt lõi và 6 ngữ cảnh phiên.
  - **Linux Network (`zeek_conn`):** Đã cài `zeek-lts 9.0.2` trên WSL2 Ubuntu 24.04 (`eth0`) và chạy song song dịch vụ `aes-collector-zeek` cùng `aes-collector`; gửi thành công các flow thật (`S0`/`SHR`/`OTH`, IPv4/IPv6, TCP/UDP) vào ClickHouse với `unparsed = 0`.
- **Cải tiến UI & vận hành đã bổ sung:**
  - Thêm khung **Xem log trực tiếp (Live)** trên `/collectors` qua `GET /api/collectors/{id}/events` (tự làm mới mỗi 5 giây, hỗ trợ tạm dừng/làm mới, chuẩn hoá múi giờ UTC để hiển thị đúng giờ địa phương).
  - Sửa lỗi trùng React key trên `/dashboard` (`CanChuY`) khi 1 máy chạy song song nhiều collector (Auth + Network).
  - Đưa toàn bộ lệnh cài đặt, kiểm tra (`journalctl`, `Get-WinEvent`) và kịch bản test (`ssh`, `nmap`, `Test-NetConnection`) vào hộp thoại **Hướng dẫn sử dụng** trên `/collectors` (sửa layout `CopyBlock` `sm:items-start`) và `collector/README.md`.
- **Lưu ý bắt buộc cho team khi triển khai trên môi trường mới:**
  1. **Quản trị viên (Admin):** Chạy `uv run python -m app.data.seed_templates` và đảm bảo các mapping (`winsec_logon`, `win_network`, `sshd_auth` v2, `zeek_conn`) đã được duyệt (`approved`) cho tenant trước khi enroll (chưa duyệt API sẽ trả `409`).
  2. **Windows Network (`win_network`):** Bắt buộc bật audit policy `Filtering Platform Connection` bằng GUID (chạy đúng mọi ngôn ngữ Windows) trong PowerShell Admin:
     `auditpol /set /subcategory:"{0CCE9226-69AE-11D9-BED3-505054503030}" /success:enable /failure:enable`
  3. **Linux / WSL2:**
     - Trên WSL2, nếu `systemctl` báo lỗi, cần bật `[boot]` → `systemd=true` trong `/etc/wsl.conf` rồi chạy `wsl --shutdown` một lần.
     - Lệnh cài Zeek trong hướng dẫn đã tự nhận phiên bản Ubuntu (`lsb_release -rs`, hỗ trợ cả `22.04` và `24.04`), tự dò card mạng mặc định (`ip route` cho WSL2/VMware/VirtualBox/máy thật), cài `DEBIAN_FRONTEND=noninteractive` để không kẹt hộp thoại Postfix, `gpg --dearmor --yes`, và gửi 1 request mẫu để sinh sẵn `conn.log` trước khi chạy `install.sh`.

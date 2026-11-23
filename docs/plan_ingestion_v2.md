# Kế hoạch nâng cấp module nạp dữ liệu — v2

> Ngày lập: 21/11/2026 · Phạm vi: `app/data/mapping/*`, `app/data/schema.py`,
> `app/api/routes_mapping.py`, giao diện `/ingest`.
> Mục tiêu: một SOC analyst tải lên log **của họ** (FortiGate, Cisco, Sysmon JSON,
> CloudTrail, rsyslog…) và ánh xạ được về bộ cột chung mà **không phải sửa Python**.

Nguyên tắc giữ nguyên từ v1: AI chỉ soạn quy tắc, bộ máy thực thi tất định; quy
tắc là YAML có phiên bản; không trường nào bị mất (rơi vào `extra_fields`).

---

## 1. Hiện trạng — đã kiểm chứng

| # | Vấn đề | Mức | Bằng chứng |
|---|---|---|---|
| P0 | **JSON lồng nhau không được trải phẳng lúc nạp thật.** `detect.py` trải phẳng (người dùng thấy `alert.signature`), nhưng `engine.parse_record` chỉ `str(v)` → cột trỏ vào `alert.signature` luôn rỗng, còn `extra_fields['alert']` là chuỗi repr Python `{'signature': ...}` (không phải JSON). | **Nghiêm trọng — mất dữ liệu im lặng** | Chạy quy tắc `rule_name: {from: alert.signature}` trên `_customer_upload/suricata.json` → `rule_name = ''` cả 3 dòng. Ảnh hưởng mọi nguồn JSON: Suricata, Winlogbeat, CloudTrail, Okta, O365. |
| P1 | `source_ip`/`destination_ip` là `Nullable(IPv4)`; giá trị IPv6 bị `_cast` trả `None` → **mất IP không báo**. Cả dạng `::ffff:10.0.0.5` (Windows hay ghi) cũng mất dù thực chất là IPv4. | Cao | `engine._cast(…, "ipv4")` chỉ gọi `IPv4Address`. |
| P2 | Chỉ 5 định dạng giờ cố định (`syslog_bsd`, `iso8601`, `epoch`, `epoch_ms`, `apache_clf`), không khai báo được `strptime` riêng. | Cao | FortiGate `date=2026-11-21 time=10:00:00`, Cisco ASA `Nov 21 2026 10:00:00`, IIS/Excel `11/21/2026 3:04:05 PM` đều không đọc được → `timestamp` rỗng → chặn nạp. |
| P3 | Không khai báo được múi giờ. Giờ không kèm múi bị coi là UTC. | Cao | Log máy đặt giờ VN (+07) lệch 7 tiếng. |
| P4 | `syslog_bsd` không có năm: log tháng 12 nạp vào tháng 1 năm sau bị gán năm mới → sự kiện ở **tương lai**. | Vừa | `_parse_time` gán thẳng `year`. |
| P5 | Không có phép trích giá trị **bên trong một trường**: regex, tách `k=v`, giải mã chuỗi JSON. | Cao | Sysmon `Hashes="SHA256=…,MD5=…"`, Windows `Message`, FortiGate `msg="…"`, trường JSON lồng trong chuỗi. |
| P6 | Thư viện mẫu text thiếu: syslog RFC 5424 (`<34>1 2026-…`), syslog có `<PRI>` đầu dòng, rsyslog dùng giờ ISO, log thuần `key=value` (FortiGate, Palo Alto dạng kv, nhiều appliance). | Cao | Dòng FortiGate bắt đầu bằng `date=` không khớp mẫu nào → người dùng phải tự viết regex. |
| P7 | Không gộp được **log nhiều dòng** (stack trace Java, một số log ứng dụng). | Vừa | `run_text` xử lý từng dòng độc lập. |
| P8 | Mảng JSON bị ép thành chuỗi; trải phẳng tối đa 3 cấp. | Vừa | CloudTrail `requestParameters.*` sâu hơn 3 cấp. |
| P9 | Không đọc được `.evtx` (nhị phân). | Thấp | Phải tự xuất XML. |
| P10 | Thiếu nhóm cột DNS / TLS / cloud / registry. | Thấp | Rơi vào `extra_fields` — vẫn truy vấn được. |
| P11 | *(phát hiện khi làm B4/B5)* **Đường web dựng YAML thiếu thông tin bước dò đã dùng**: CSV/TSV/XML bị giao diện gửi thành `"text"` → `build-yaml` đòi regex và hỏng; CEF/LEEF không có `kv_fields` → `src`, `dst`, `spt`… ra rỗng; `k=v` trong `msg` syslog chỉ bước dò bóc. | **Nghiêm trọng** | `page.jsx`: `format: phanTich?.format === "jsonl" ? "jsonl" : "text"`; `BuildRequest` không có `kv_fields`. Test web trong `test_ingest_v2.py` hỏng cả 5 trên code cũ. |

---

## 2. Thiết kế sửa

### B0 — Trải phẳng JSON lúc nạp (P0, P8)

- Chuyển `flatten()` sang `engine.py` (một định nghĩa duy nhất; `detect.py` gọi lại) —
  tránh lặp lại đúng bài học "hai đường code làm cùng một việc".
- `Parser.parse_record` trải phẳng trước khi ánh xạ. Độ sâu mặc định nâng lên **8**.
- Giá trị dict/list còn sót (mảng, quá độ sâu) được ghi bằng `json.dumps` (JSON hợp lệ),
  không phải `str()` (repr Python).
- Vẫn giữ khoá gốc chưa trải phẳng? **Không** — khoá trải phẳng là thứ người dùng thấy ở bước dò.

### B1 — IP: IPv4-mapped, IPv6, cột địa chỉ dạng chữ (P1)

- `_cast(…, "ipv4")`: chấp nhận `::ffff:a.b.c.d` và `[a.b.c.d]` → trả IPv4.
- Thêm 2 cột `source_address`, `destination_address` (`String`, theo đúng tên ECS
  `source.address`): **luôn** giữ IP dạng chuẩn hoá, kể cả IPv6. Bộ máy tự điền khi
  `source_ip`/`destination_ip` được ánh xạ — không phải khai báo thêm trong YAML.
- IPv6 thật → `source_ip = NULL` (như cũ, không phá truy vấn/bảng gold đang chạy) nhưng
  `source_address` có giá trị và **không còn đếm là lỗi ép kiểu**.
- Cột mới để `Role.META` ở v2 (AI chưa thấy) để không đụng module AI/điều tra đã ổn định.
- Migration: `database/clickhouse/06_ingest_v2.sql` (`ALTER TABLE … ADD COLUMN IF NOT EXISTS`).

> **Vì sao không đổi thẳng cột sang `IPv6`:** đúng về lâu dài, nhưng kéo theo sửa bảng
> gold (khoá `IPv4`), `compiler.py`, `routes_dashboard.py`, `routes_events.py`, guardrail
> và prompt AI — tức đụng các module đang chạy ổn. Để làm thành một bước riêng (mục 4).

### B2 — Giờ: strptime, múi giờ, tự đoán, sửa năm syslog (P2, P3, P4)

- `parse:` nhận thêm:
  - `auto` — thử lần lượt các định dạng phổ biến (danh sách cố định, tất định).
  - chuỗi `strptime` bất kỳ có chứa `%`, ví dụ `parse: "%Y-%m-%d %H:%M:%S"`.
- Thêm `timezone:` cho `FieldSpec` — `"+07:00"`, `"Asia/Ho_Chi_Minh"`, `"UTC"`. Chỉ áp cho
  giờ **không kèm múi**; giờ đã có múi giữ nguyên rồi quy về UTC.
- `syslog_bsd` (và strptime không có `%Y`): nếu ra thời điểm > hiện tại + 1 ngày thì lùi
  một năm.
- `detect.guess_time_format` nhận ra thêm các dạng thường gặp và đề xuất chuỗi strptime.

### B3 — Bước `derive`: trích trường từ trường (P5)

Bước mới giữa *bóc* và *ánh xạ*, chạy theo thứ tự khai báo, mỗi bước sinh thêm trường thô:

```yaml
derive:
  - {from: Hashes, kv: {pair_sep: ",", kv_sep: "="}, prefix: "hash."}    # hash.SHA256
  - {from: msg, regex: 'user=(?P<msg_user>\S+)'}                         # msg_user
  - {from: requestParameters, json: true, prefix: "req."}               # chuỗi JSON → trường
```

- Ba phép: `regex` (nhóm có tên → trường), `kv` (tách cặp), `json` (giải mã + trải phẳng).
- Không đè trường đã có; trường nguồn đã dùng bởi derive không bị đẩy vào `extra_fields`
  hai lần (trường sinh ra thì vẫn vào nếu không được ánh xạ).
- Không `eval`, không gọi mạng — giữ đúng nguyên tắc v1.

### B4 — Mẫu text mới, log key=value, log nhiều dòng (P6, P7)

- `KNOWN_PATTERNS` thêm: `syslog_rfc5424`, `syslog_pri_bsd` (có `<PRI>`), `syslog_iso`
  (rsyslog `RSYSLOG_FileFormat`), `kv_line` (cả dòng là `k=v`, giá trị có thể trong ngoặc kép).
- `kv_sep: quoted` — kiểu tách `k=v` chấp nhận `k="giá trị có dấu cách"` (FortiGate).
- `parse.multiline: {start: '<regex>'}` — dòng **không** khớp `start` được nối vào sự kiện trước.

### B5 — Giao diện, `build-yaml`, tài liệu

- `mapping-table.jsx`: thêm `auto` + "tự nhập strptime" + ô múi giờ vào phần ⚙.
- `routes_mapping.py::build_yaml` truyền `timezone` và `parse` tự do.
- Cập nhật `docs/ingestion_module.md` (bảng phép biến đổi, các bẫy mới).

---

## 3. Cách kiểm chứng

- Test mới `tests/test_ingest_v2.py` cho từng bước (B0–B4), dùng log mẫu thật thu nhỏ.
- Toàn bộ test cũ phải giữ nguyên kết quả (mốc trước khi sửa: 283 đạt, 4 hỏng sẵn ở
  `test_api.py`/`test_security_agent.py` — không thuộc module này).
- Chạy migration trên ClickHouse local, nạp lại 4 nguồn demo, so số dòng không đổi.

---

## 4. Để sau (ngoài phạm vi v2)

| Việc | Lý do hoãn |
|---|---|
| Đổi `source_ip`/`destination_ip` sang `IPv6` toàn hệ thống | Đụng bảng gold + compiler + dashboard + AI; cần một đợt riêng có test hồi quy. |
| Đưa `source_address` vào danh mục AI | Cần cập nhật prompt và đánh giá lại AI. |
| Đọc `.evtx` trực tiếp | Thêm thư viện ngoài (`python-evtx`); tạm hướng dẫn xuất XML. |
| Nhóm cột DNS/TLS/cloud | Chờ dữ liệu thật chứng minh nhu cầu (đường "đề bạt" từ `extra_fields`). |
| ~~Thư viện mẫu dựng sẵn cho FortiGate, Cisco ASA, Sysmon JSON, CloudTrail~~ | ✅ Làm ở B6 (bên dưới). |

---

## 5. Tiến độ

| Bước | Trạng thái | Ghi chú |
|---|---|---|
| B0 JSON lồng | ✅ | `engine.flatten` dùng chung, độ sâu 8 |
| B1 IP | ✅ | `normalize_ip`, cột `source_address`/`destination_address`, migration `06_ingest_v2.sql` đã chạy trên ClickHouse local (lấp 623 dòng cũ) |
| B2 Giờ | ✅ | `app/data/mapping/timeparse.py` |
| B3 derive | ✅ | `regex` · `kv` · `json` |
| B4 Mẫu text / multiline | ✅ | `syslog_rfc5424`, `syslog_iso`, `<PRI>` cho BSD, `kv_line`, `multiline` |
| B5 UI + tài liệu | ✅ | sửa P11; ô strptime + múi giờ trong ⚙; `docs/ingestion_module.md` |

Sửa thêm khi test giao diện (21/11):

- Trang điền sẵn `parse: "iso8601"` cứng cho cột thời gian → syslog `Mar  7 03:12:41`
  ra `timestamp` rỗng cả file. Nay dùng `time_format` máy chủ đoán, không có thì `auto`.
- Hai trường cùng gợi ý một cột (FortiGate `date` + `time`) → build-yaml báo trùng. Nay chỉ
  điền trường đầu.
- Giờ đọc hỏng không được đếm → chạy thử chỉ báo "timestamp rỗng". Nay đếm vào
  `cast_failures` kèm giá trị mẫu, hiện ở kết quả chạy thử.
- YAML từ giao diện không có `type:` → chuỗi đi thẳng vào cột IPv4/UInt16. Nay bộ máy ép
  theo kiểu cột đích (`engine.effective_type`).
- Xem trước hiện `extra_fields` thành `[object Object]`.

Kiểm chứng: `tests/test_ingest_v2.py` 38 test. Toàn bộ suite 320 đạt, 4 hỏng
**sẵn có từ trước** (`test_api.py` ×3, `test_security_agent.py` ×1 — không thuộc
module này). Chưa kiểm trên giao diện thật trong trình duyệt; backend container
phải build lại mới có code mới.


---

## 6. B6 — Mẫu thiết bị phổ biến + tự nhận diện (21/11/2026)

### Kết quả trên log THẬT (bộ test `elastic/integrations`)

| Mẫu | Bản ghi | Bóc tách | Ghi chú |
|---|---|---|---|
| `fortigate` | 141 | **98,6%** | 2 dòng bị loại là rác thật (`date=` rỗng). IPv6 thật giữ được. |
| `cisco_asa` | 375 | **99,2%** | 3 dòng bị loại: header không có giờ (`<166>10.1.1.1 %ASA-...`). |
| `sysmon` | 221 | **100%** | Winlogbeat + NXLog; có IPv6 thật ở EventID 3. |
| `aws_cloudtrail` | 12 | **100%** | JSONL và vỏ S3 `{"Records": [...]}`. |

Chạy lại: `bash scripts/fetch_vendor_samples.sh && uv run python scripts/eval_templates.py`.
Log Elastic **không commit** (Elastic License 2.0) — `datasets/raw/_vendor/` nằm trong `.gitignore`;
test trong repo dùng log viết tay cùng định dạng (`tests/test_templates.py`).

### Bộ máy phải thêm để log thật chạy được

| Thêm | Vì sao (log thật nào đòi) |
|---|---|
| `fallback:` cho mỗi cột | FortiGate: `eventtime` ở bản mới, chỉ `date`+`time` ở bản cũ. Sysmon: Winlogbeat `winlog.event_data.X` vs NXLog `X`. |
| `epoch` tự nhận giây / ms / µs / **ns** theo số chữ số | FortiGate `eventtime` 19 chữ số (nano giây) lẫn 10 chữ số trong cùng file. |
| Bóc vỏ JSON `{"Records": [...]}` / `{"events": [...]}` | CloudTrail tải từ S3; file xuất SIEM. Trước đây cả file thành MỘT bản ghi. |
| Dòng không đọc được giờ → "không bóc được" (kèm lý do), không chặn cả file | Trước đây 1 dòng rác trong 1 triệu dòng = không nạp được gì. Nay ngưỡng `parse_rate` quyết định. |
| `null_dash` coi `N/A`, `null`, `(null)` là rỗng | FortiGate `user="N/A"` thành "tài khoản" bị dò nhiều nhất. |
| Enum `event_category` thêm `iam`, `configuration`, `intrusion_detection`, `registry`; `observer_type` thêm `cloud` | Guardrail AI chặn giá trị ngoài enum — không thêm thì AI không lọc được log CloudTrail/IPS. |
| `/analyze` trả `template_matches` (+ YAML) | Tải log FortiGate lên → "khớp mẫu FortiGate" → một nút, khỏi ánh xạ tay. |
| Sửa `_doc_sample`: bóc vỏ JSON rồi lấy từng bản ghi tới giới hạn | File CloudTrail S3 > 20 KB bị cắt giữa JSON → chạy thử/nhận diện hỏng. |
| `docker-compose`: gắn `./mappings` vào backend | Sửa/thêm mẫu không phải build lại image. |

### Nhận diện mẫu — không nhận nhầm

Đã chạy trên 14 file: mỗi file của hãng nhận đúng mẫu của nó; Suricata, CEF, rsyslog
(không có mẫu) → **không khớp** (không gợi ý bừa). Điểm = tỉ lệ bóc × (0,5 + 0,5 × độ lấp cột);
ngưỡng bóc ≥ 80%, điểm ≥ 0,5.

### Còn lại

- Cisco ASA: hơn 2.000 mã thông điệp; mẫu bóc IP/cổng cho ~40 mã an ninh phổ biến. Mã khác
  vẫn nạp được (message + mã), thêm mã = thêm một bước `derive`.
- Log không ghi giờ (một số header ASA) bị loại thay vì dùng giờ nhận — giờ nhận làm
  `event_id` đổi mỗi lần nạp lại → nhân đôi dữ liệu.
- Giao diện chưa có ô nhập `multiline`/`derive` — sửa trong YAML ở bước 3.

---

## 7. B7 — Mở rộng thư viện mẫu + tải `.evtx` trực tiếp

Mục tiêu: phủ các nguồn mà SOC nào cũng có, và bỏ bước "tự xuất XML" cho log Windows.

| Việc | Vì sao |
|---|---|
| Mẫu `windows_security` (Winlogbeat JSON) | Nguồn số 1 của SOC: đăng nhập 4624/4625/4648/4672, khoá tài khoản 4740, Kerberos/NTLM 4768/4769/4771/4776, tạo/sửa tài khoản & nhóm 4720–4738, tiến trình 4688, tác vụ lịch 4698, xoá log 1102. Mẫu cũ `winsec_logon` chỉ có 4624/4625 dạng phẳng. |
| Mẫu `suricata_eve` | IDS phổ biến nhất: alert, dns, http, tls, flow trong cùng một file EVE JSON. |
| Mẫu `zeek_json` | Zeek conn/dns/http dạng JSON (dạng TSV đã đọc được từ trước). |
| Mẫu `paloalto` | Palo Alto PAN-OS syslog CSV: TRAFFIC, THREAT, SYSTEM, CONFIG, GLOBALPROTECT. |
| Đọc `.evtx` trực tiếp | Analyst thường có sẵn file `.evtx` lấy từ máy bị nghi ngờ; bắt xuất XML trước là rào cản. |

Kiểm trên log thật của `elastic/integrations` như B6.

### Kết quả B7 (21/11/2026)

| Mẫu | Log thật | Bóc tách | Nhận diện |
|---|---|---|---|
| `windows_security` | 38 sự kiện, 18 EventID | **97,4%** (1 bản test không có giờ) | đúng, đứng trên `sysmon` |
| `suricata_eve` | 63 (alert, dns, tls, http, flow, ssh, fileinfo) | **100%** | đúng |
| `zeek_json` | 36 (conn, dns, http) | **100%** | đúng |
| `paloalto` | 233 (TRAFFIC, THREAT, GLOBALPROTECT, AUTH, CONFIG, audit) | **100%** | đúng |

Tám mẫu thiết bị, mỗi mẫu đều được nhận diện đúng ở vị trí số 1 trên log thật của chính nó;
CEF và rsyslog (chưa có mẫu) không bị gợi ý nhầm.

Bộ máy thêm để log thật chạy được:

| Thêm | Log thật nào đòi |
|---|---|
| `derive: unprefix` | Windows: `winlog.event_data.X` (Winlogbeat) = `X` (NXLog, XML, .evtx) → một mẫu cho cả ba. |
| `derive: csv` + `when:` | PAN-OS: CSV theo VỊ TRÍ, mỗi loại log một bố cục; URL có dấu phẩy trong ngoặc kép. |
| Số nguyên hex `0x344` | Windows ghi `ProcessId`, `NewProcessId` dạng hex. |
| Mẫu dạng bản ghi nhận cả JSON lẫn XML theo NỘI DUNG | Cùng mẫu `windows_security`/`sysmon` đọc Winlogbeat JSON và Event Viewer XML / .evtx. |
| Đọc `.evtx` (`app/data/upload.py::evtx_to_xml`) | Analyst có sẵn file .evtx lấy từ máy nghi bị xâm nhập. |

### `.evtx` — đã chạy thật (21/11/2026)

`python-evtx` 0.8.1 (Apache 2.0) đã thêm vào `pyproject.toml`. Kiểm trên 6 file `.evtx` THẬT
ghi lại kỹ thuật tấn công (`sbousseaden/EVTX-ATTACK-SAMPLES`), đi đúng đường tải lên:

| File | Sự kiện | Mẫu tự nhận | Bóc |
|---|---|---|---|
| CA_4624_4625_LogonType2 (dò mật khẩu) | 4 | windows_security | 100% — 4625 ra `bad_password` |
| LM_WMI_4624_4688 (lateral movement) | 8 | windows_security | 100% |
| Guest_added_to_admins_4732 | 2 | windows_security | 100% |
| DE_1102_security_log_cleared (1 MB) | 112 | windows_security | 100% — 373 ms |
| CA_sysmon_hashdump_meterpreter | 9 | sysmon | 100% — lộ tiến trình `voice_mail.msg.exe` |
| LM_DCOM_MSHTA_Sysmon | 2 | sysmon | 100% |

Log thật lộ thêm chỗ mẫu chưa phủ, đã sửa: Sysmon EventID 8/10 dùng `SourceImage` (không có
`Image`); Windows 4663 `ObjectName`; Windows 5156/5157 (kết nối qua tường lửa Windows).

Chạy lại: `bash scripts/fetch_vendor_samples.sh && uv run python scripts/eval_templates.py evtx`.

**Bẫy khi thêm phụ thuộc:** `docker compose restart backend` HỎNG sau `uv add` — Docker Desktop
gắn từng FILE (`./uv.lock:/app/uv.lock`) theo inode, mà `uv add` ghi `uv.lock` thành file mới.
Phải tạo lại container: `docker compose up -d --no-build --force-recreate backend`.

---

## 8. Lộ trình còn lại — tới mục tiêu "mọi loại log → ECS"

"Mọi loại log" không đạt được bằng cách viết sẵn mẫu cho từng loại (Elastic có hơn 400
integration và vẫn chưa đủ). Cách khả thi có ba chân:

1. **Mẫu dựng sẵn** cho các nguồn phổ biến — xong 8 nguồn (B6–B7).
2. **Công cụ cho phần đuôi dài**: log lạ thì người dùng tự ánh xạ được nhanh, có AI hỗ trợ
   ở giai đoạn thiết kế — mới có phần ánh xạ TÊN trường, chưa có phần BÓC dòng text.
3. **Đo được**: chứng minh bằng con số rằng kết quả đúng ECS — CHƯA có.

Còn lại, theo thứ tự ưu tiên:

| # | Việc | Vì sao | Cỡ |
|---|---|---|---|
| **B8** | **Lớp tên ECS**: view `soc.ecs_events` đặt tên cột theo ECS (`source.ip`, `user.name`, `event.category`…) + bảng tra `ecs_field ↔ cột nội bộ` | Hiện cột tên `source_ip`, không phải `source.ip`. Analyst quen ECS / rule Sigma / Elastic viết truy vấn bằng tên ECS. Đây là chỗ hệ thống "theo ECS" về mặt TÊN, không chỉ về khái niệm. | Nhỏ |
| **B9** | **Đo độ đúng ECS** (`coverage.py`, M1–M4 trong tài liệu đang ❌): so kết quả ánh xạ với file `*-expected.json` của `elastic/integrations` — đó là đầu ra ECS do chính Elastic chuẩn hoá | Biến "ánh xạ được" thành con số kiểm chứng được cho báo cáo: % trường khớp ECS theo từng mẫu. Hiện chỉ đo được tỉ lệ BÓC, chưa đo ĐÚNG. | Vừa |
| **B10** | **AI hỗ trợ bóc log text lạ**: log không khớp mẫu nào (log ứng dụng, Java…) → AI đề xuất regex có nhóm tên, định dạng giờ, `multiline`, `derive`; chạy thử ngay trên mẫu; người duyệt. Kèm thư viện mẫu kiểu grok (IP, giờ, user…) | Phần đuôi dài. Hiện log text lạ bắt người dùng tự viết regex — rào cản lớn nhất còn lại. Vẫn giữ nguyên tắc: AI chỉ soạn, bộ máy thực thi tất định. | Vừa–lớn |
| **B11** | **Giao diện cho `derive` / `multiline` / `fallback`** | Hiện chỉ sửa được trong ô YAML ở bước 3. | Vừa |
| **B12** | **Mở rộng bộ cột** theo đường "đề bạt": `user_target_name` (4732: "ai" thêm "ai" vào nhóm — người làm vs người bị tác động), `dns_question_name`, `registry_path`, `cloud_account_id`/`cloud_region`, `tls_server_name`; đổi `source_ip`/`destination_ip` sang kiểu IPv6 | Các khái niệm này đang nằm ở `extra_fields` (AI không thấy, truy vấn chậm) hoặc chen vào cột gần nghĩa (`url_domain` chứa cả SNI lẫn tên DNS). Đụng module AI/dashboard → cần đợt riêng. | Lớn |
| **B13** | **Thêm mẫu** cho nguồn phổ biến còn thiếu: Linux auditd, IIS W3C, Nginx, Microsoft Entra ID (Azure AD) sign-in, Office 365 audit, Okta, Kubernetes audit, CrowdStrike/Defender; thêm mã Cisco ASA | Mỗi mẫu ~1 giờ khi đã có công cụ (B6–B7), kiểm bằng log Elastic như cũ. | Nhỏ mỗi cái |
| **B14** | **Vận hành**: cảnh báo khi tỉ lệ bóc của một nguồn tụt (hãng đổi định dạng sau nâng cấp firmware); nguồn im lặng (T1562); nạp file lớn hơn 20 MB theo luồng; collector dùng nhận diện mẫu | Ánh xạ đúng hôm nay chưa chắc đúng sau khi thiết bị nâng cấp — phải phát hiện được. | Vừa |

### Thế nào là "xong"

- Mỗi mẫu dựng sẵn có con số **% trường khớp ECS** so với đầu ra của Elastic (B9), ≥ 90% cho
  các trường trong bộ cột.
- Log không có mẫu: người dùng đi từ tải file → nạp được **không phải tự viết regex** (B10).
- Analyst truy vấn được bằng **tên trường ECS** (B8).
- Thiết bị đổi định dạng thì hệ thống **báo**, không âm thầm nạp sai (B14).

Đề xuất thứ tự: **B8 → B9 → B10**, rồi B13 song song theo nhu cầu khách hàng; B12 làm khi
có đợt sửa module AI.

---

## 9. Kết quả B8 – B10 (22/11/2026)

### B8 — Lớp tên ECS ✅

- `app/data/ecs.py`: nơi DUY NHẤT khai báo `tên ECS ↔ cột nội bộ` (60 trường: 49 ECS chuẩn,
  5 tính từ nhiều cột như `related.ip`, `event.duration` nano giây; 6 không có trong ECS
  để dưới tiền tố `soc.*`). Sinh ra `database/clickhouse/07_ecs_view.sql`.
- View `soc.ecs_events`: `SELECT \`source.ip\`, count() FROM soc.ecs_events WHERE
  \`event.category\` = 'authentication' …`. `source.ip` lấy từ `source_address` → **có cả IPv6**.
- `SQL SECURITY INVOKER`: đã kiểm trên ClickHouse thật — tài khoản acme chỉ thấy acme, globex
  chỉ thấy globex; tài khoản AI không được cấp (AI vẫn dùng bộ cột có guardrail).
- `GET /api/mapping/ecs`: bảng tra cho giao diện / tài liệu.
- Sửa ở lớp ECS (không đụng bảng nội bộ / AI / dashboard): `event.kind = flow` không phải
  giá trị ECS hợp lệ → view trả `event`.

### B9 — Đo độ đúng ECS so với Elastic ✅

`app/data/coverage.py` + `scripts/ecs_accuracy.py`: chạy mẫu trên từng bản ghi test của
`elastic/integrations` và so với `*-expected.json` (đầu ra ECS của chính Elastic). 33 cặp file,
1.090 bản ghi, 34 trường ECS có giá trị chuẩn hoá.

| | Lần đo đầu | Sau khi sửa theo kết quả đo |
|---|---|---|
| M1 bóc tách | 99,5% | 99,5% |
| **M2 độ phủ** (Elastic có giá trị → ta cũng có) | 87,8% | **97,3%** |
| **M3 độ đúng** (cả hai có → khớp) | 90,9% | **96,8%** |

| Mẫu | M2 phủ | M3 đúng |
|---|---|---|
| aws_cloudtrail | 100% | 100% |
| suricata_eve | 99,8% | 99,8% |
| sysmon | 87,9% → 99,5% | 82,5% → 99,9% |
| windows_security | 96,2% → 99,3% | 85,1% → 99,6% |
| zeek_json | 88,4% → 96,5% | 90,3% → 99,8% |
| cisco_asa | 76,8% → 97,3% | 99,7% |
| paloalto | 97,9% → 96,8% | 84,0% → 93,4% |
| fortigate | 93,3% → 94,3% | 86,1% → 87,5% |

**Lỗi thật mà phép đo tìm ra và đã sửa:** Sysmon/Windows lấy giờ gửi của shipper thay vì giờ
sự kiện; Windows `user.name` của thay đổi tài khoản phải là người THỰC HIỆN; Kerberos UPN;
Sysmon `network.direction` phải là `ingress/egress` (log từ chính máy); Zeek `source.bytes`
là byte tầng IP, hai đầu nội bộ = `internal`; PAN dùng số serial làm hostname, `rule.name`,
chiều mạng suy sai; FortiGate lấy nhóm làm miền, lọc web xếp `web`; ASA thiếu tiến trình và
NAT 305011/305012; Sysmon EventID 4/19/20/21, Windows 1102/4740 sai nhóm.

**Khác biệt CỐ Ý (ghi rõ, không "sửa cho khớp"):**

| Chỗ | Elastic | Ta | Vì sao giữ |
|---|---|---|---|
| `event.outcome` của tường lửa chặn | FortiGate `success`, Palo Alto `failure` | luôn `failure` | Elastic tự mâu thuẫn; analyst cần MỘT truy vấn "bị chặn" cho mọi hãng |
| `@timestamp` FortiGate | `date`+`time` coi là UTC, bỏ `eventtime` | `eventtime` (epoch tuyệt đối) | `eventtime` không phụ thuộc múi giờ — đúng hơn |
| `@timestamp` Palo Alto | Receive Time (máy quản lý nhận) | Generated Time (lúc xảy ra) | dữ liệu test lệch 6 tháng giữa hai cột; ECS: "lúc sự kiện xảy ra" |
| IPS/threat FortiGate, Botnet Filter ASA | `network` | `intrusion_detection` | Elastic dùng `intrusion_detection` cho threat của Palo Alto — ta thống nhất |
| GlobalProtect đăng nhập | `network` | `authentication` | câu hỏi "đăng nhập VPN hỏng" phải lọc được |
| Sysmon/Windows `observer.*` | không có | có | chỉ là trường thêm (M4), không sai |

Thêm vào bộ máy: `lookup` dùng được với `concat` (suy một giá trị từ HAI trường);
enum `network_direction` thêm `external/ingress/egress` theo ECS.

### B10 — Bóc log text chưa có mẫu ✅

- `app/data/mapping/infer.py` (TẤT ĐỊNH, không AI): nhận dạng token (giờ ISO/syslog/Apache/
  log4j/epoch, mức log, `[ngoặc]`, `"chuỗi"`, IP, `chương_trình[pid]:`, k=v), tìm phần đầu
  dòng có cấu trúc ở ≥ 90% sự kiện, tự phát hiện **log nhiều dòng** (stack trace), sinh regex
  có nhóm tên. Chỉ dấu phân cách (`-`, `:`) mới là chữ cố định — tên logger giống nhau trong
  vài dòng mẫu vẫn là TRƯỜNG (tránh học thuộc mẫu). Không có giờ → không đoán bừa.
- Bước dò: không khớp mẫu nào, hoặc chỉ khớp mẫu bắt-tất-cả `iso_kv` → dùng suy luận.
  Kiểm trên log4j/Java nhiều dòng, Python logging, nginx error, syslog ứng dụng, VPN tự chế.
- `POST /api/mapping/infer-pattern` + nút "AI đặt tên trường có nghĩa hơn": AI chỉ đặt lại
  tên / chỉnh regex; kết quả **bị loại** nếu: lượng từ lồng nhau (ReDoS), không biên dịch,
  khớp kém hơn bản nháp, hoặc làm mất mốc thời gian của bản nháp. Bị loại → giữ bản nháp,
  báo lý do. Gửi tối đa 15 dòng, chỉ khi người dùng bấm.
- Lỗi cũ tìm ra khi làm B10: log có mili giây sau dấu phẩy (`09:00:00,123`, Python/log4j) bị
  nhận nhầm là **CSV**. Đã sửa.

### Còn lại

B11 (giao diện cho `derive`/`multiline`/`fallback`), B12 (mở rộng bộ cột, IP kiểu IPv6 —
đụng module AI), B13 (thêm mẫu), B14 (vận hành: cảnh báo tỉ lệ bóc tụt).
FortiGate/PAN `M3` dưới 90% chủ yếu do các khác biệt cố ý ở bảng trên.

---

## 10. B11 — Giao diện cho derive / multiline / fallback / ghép trường ✅ (22/11/2026)

Trước: các tính năng này chỉ sửa được trong ô YAML ở bước 3, và người dùng **không thấy**
trường mới sinh ra để ánh xạ.

| Ở đâu trên giao diện | Làm được gì | YAML sinh ra |
|---|---|---|
| Bước 2 → "Bóc thêm trường · log nhiều dòng (nâng cao)" | Thêm bước: tách k=v, regex có nhóm tên, giải mã JSON, bỏ tiền tố; tiền tố tên trường mới; điều kiện "chỉ khi" (`EventID == 4688`) | `derive:` |
| cùng chỗ | Regex nhận dòng mở đầu sự kiện (log nhiều dòng) | `parse.multiline.start` |
| Nút "Áp dụng" | Chạy **chính bộ máy nạp** trên mẫu (`POST /api/mapping/preview-fields` → `engine.preview_fields`) → bảng ánh xạ hiện ngay trường mới; giữ ánh xạ đã chọn cho trường còn tồn tại | — |
| ⚙ của một cột → "Ghép thêm trường" | `date` + `time` (FortiGate) — định dạng giờ áp lên chuỗi đã ghép | `concat:` |
| ⚙ → "Trống thì lấy từ" | Chuỗi nguồn dự phòng, kế thừa biến đổi / định dạng giờ | `fallback:` lồng nhau |

Điểm thiết kế: xem trước KHÔNG có bản dò riêng — `engine.preview_fields` dùng đúng
`Parser`, `group_multiline`, `read_delimited`, `xml_records`, `apply_derive` của lúc nạp (tránh
lặp lại bẫy 4). Trường đã được derive tách ra (`Hashes`) không bị gợi ý ánh xạ nguyên khối.
Bước derive sai cú pháp → 400 "bước derive N: …" ở cả xem trước lẫn dựng YAML.

Kiểm chứng: `tests/test_ui_b11.py` (đường web đầy đủ: FortiGate ghép ngày giờ + nguồn dự
phòng, Sysmon tách Hashes, Java nhiều dòng, điều kiện `when`, 4 kiểu bước sai). Chưa kiểm
bằng trình duyệt.

Giới hạn còn lại: `fallback` trên giao diện kế thừa định dạng giờ của nguồn chính — chuỗi có
định dạng khác nhau (FortiGate `eventtime` epoch → `date` chuỗi) vẫn phải viết trong YAML;
mẫu `fortigate` dựng sẵn đã làm việc này.

---

## 11. B13 — Thêm 7 mẫu + mã Cisco ASA ✅ (22/11/2026)

Đo so với đầu ra ECS của Elastic (`scripts/ecs_accuracy.py`), log thật của `elastic/integrations`:

| Mẫu mới | Bản ghi | Bóc | Phủ | Đúng |
|---|---|---|---|---|
| `linux_auditd` | 74 | 98,6% | 94,7% | **100%** |
| `iis_w3c` (kể cả Exchange) | 33 | 100% | 99,7% | **100%** |
| `nginx_access` | 14 | 100% | 100% | **100%** |
| `entra_signin` (Event Hub + Graph API) | 9 | 100% | 100% | **100%** |
| `o365_audit` | 85 | 100% | 85,8%* | 99,8% |
| `okta_system` | 28 | 96,4%** | 98,3% | **100%** |
| `k8s_audit` (gốc, AKS, GKE) | 6 | 100% | 81,2% | **100%** |

\* Elastic đặt `host.name` = tên tenant (`mytenant.onmicrosoft.com`) — tenant không phải máy,
cố ý không theo. \*\* 1 bản test có giờ hỏng (`19: 49: 51`).

**Toàn bộ 15 mẫu, 1.341 bản ghi: bóc 99,5% · phủ 96,7% · đúng 97,1%.** Mọi mẫu được nhận diện
đúng ở vị trí số 1 trên log của chính nó; gợi ý phụ chỉ hiện khi điểm gần (≤ 0,2).

Cisco ASA thêm: 710003/710005 (truy cập vào chính ASA bị chặn), 113008/113012/113015 (AAA
CSDL cục bộ), 111008/111010 (lệnh quản trị — thấy được `no logging enable`), 400xxx (chữ ký
IDS), 716xxx/722xxx/734001 (phiên VPN).

### Bộ máy thêm để log thật chạy được

| Thêm | Vì sao |
|---|---|
| `engine.split_lines` thay `str.splitlines()` ở mọi chỗ tách log | **Lỗi nạp thật:** `splitlines()` cắt ở `\x1d` — auditd enriched dùng đúng ký tự đó, mỗi bản ghi bị cắt đôi |
| `parse.skip_prefix` | IIS ghi `#Software/#Fields:` mỗi lần khởi động — không tính là dòng hỏng |
| Biến đổi `plus_to_space` | IIS ghi dấu cách trong User-Agent thành `+` |
| Biến đổi `first_public_ip` | Chuỗi X-Forwarded-For: IP công cộng đầu tiên là máy khách gốc |
| `event_category` thêm `session`, `email` (ECS) | PAM/Okta phiên; Exchange |
| Phép đo ghép cặp theo `event.original` khi số bản ghi lệch | Pipeline Elastic bỏ một số dòng — trước đây cả file bị loại khỏi phép đo |

Thư viện mẫu: **20 mẫu** (5 đang chạy + 15 thiết bị / dịch vụ).

---

## 12. B14 — Sức khoẻ nguồn log ✅ (22/11/2026)

Đã có từ PR collector: collector **mất kết nối** (không heartbeat) → "Cần chú ý" trên dashboard.
B14 làm ba thứ còn thiếu — đều là lỗi IM LẶNG, dữ liệu vẫn chảy nhưng sai hoặc vơi dần:

| Tín hiệu | Ví dụ thật | Vì sao nguy hiểm |
|---|---|---|
| **Sự kiện ngừng chảy dù agent vẫn sống** | heartbeat đều nhưng 3 giờ không có sự kiện auditd / Security | Kẻ tấn công tắt auditd, đổi audit policy, xoá log (T1562.001/.002, T1070.001) — agent vẫn "online" nên cảnh báo cũ không bắt được |
| **Tỉ lệ bóc tụt** | nâng firmware FortiGate, 40% dòng không còn khớp | collector gửi lô với `enforce_quality=False` → dòng hỏng dồn lại âm thầm |
| **Trường quan trọng rỗng dần** | hãng đổi `srcip` → `src_ip`: regex vẫn khớp, `source_ip` 95% → 0% | không lỗi nào báo; mọi truy vấn theo IP trả rỗng |

Thiết kế:

- Mỗi lần nạp ghi thêm **độ lấp của các cột ánh xạ** vào `dq_results` (`check_name='fill'`,
  `severity='info'`) — làm nền so sánh, không cần bảng mới.
- `app/data/health.py` (tất định, không AI): mức "bình thường" của MỖI NGUỒN = trung vị các lần
  nạp trước; so lần gần nhất với mức đó. Nhịp gửi bình thường của MỖI COLLECTOR = trung vị
  khoảng cách giữa các lô có sự kiện.
- Ngay lúc nạp: lệch so với mức thường → cảnh báo trong kết quả (chạy thử trên giao diện thấy
  ngay "tỉ lệ bóc 62%, nguồn này thường 99%") và ghi `dq_results` mức `warn`.
- `GET /api/sources/health`; ba loại mục mới trong "Cần chú ý" của dashboard; huy hiệu sức
  khoẻ ở danh sách nguồn trang nạp dữ liệu.

### Kết quả B14

Kiểm trên PostgreSQL + ClickHouse THẬT (nguồn thử `b14_demo`, đã dọn sau khi kiểm):

| Lần nạp | Tỉ lệ bóc | Cảnh báo |
|---|---|---|
| FortiGate bình thường × 4 | 100% | — (đang học mức thường) |
| Đổi tên trường `srcip` → `src_ip` | **100%** | `field_drop`: `source_ip` 25%, thường 97,5% — tỉ lệ bóc vẫn đẹp, chỉ cảnh báo này bắt được |
| Một nửa số dòng hỏng định dạng | 50% | `parse_drop`: thường 100% → nguồn **critical** |

| Thành phần | Nơi |
|---|---|
| Logic (tất định, trung vị, "đang học" khi < 3 lần nạp) | `app/data/health.py` |
| Ghi độ lấp từng cột mỗi lần nạp + cảnh báo lệch | `pipeline.ingest` → `dq_results` (`fill`, `drift_*`) |
| Chạy thử báo ngay "khác thường so với các lần nạp trước" | `/api/ingest/dry-run` → `drift` |
| `GET /api/sources/health` | trạng thái `ok / learning / warn / critical` + lý do |
| Dashboard "Cần chú ý" | 3 loại mới; `events_stopped` (agent sống mà hết sự kiện) tô đỏ |
| Trang nạp dữ liệu | chấm màu sức khoẻ + lý do cạnh từng nguồn |

Ngưỡng (đổi trong `health.py`): tụt ≥ 10 điểm % cảnh báo, ≥ 30 nghiêm trọng; cột thường ≥ 50%
mà còn ≤ một nửa; im lặng > max(30 phút, 6 × nhịp gửi bình thường của CHÍNH collector đó);
cần ≥ 20 dòng mới kết luận; collector gửi lô nhỏ thì gộp nhiều lô.

Không làm ở B14 (để sau): nạp file > 20 MB theo luồng; collector tự nhận diện mẫu.

**Lộ trình mục 8 còn lại: B12** → xong ở mục 13.

---

## 13. B12 — Mở rộng bộ cột + IP kiểu IPv6 ✅ (22/11/2026)

Bộ cột 59 → **65**. Mục 8 của lộ trình đã xong hết (B8–B14).

### Sáu cột mới (AI thấy được, có tên ECS)

| Cột | ECS | Vai trò | Trước B12 nằm ở đâu | Câu hỏi điều tra mở ra |
|---|---|---|---|---|
| `user_target_name` | `user.target.name` | IDENTIFIER | `extra_fields` (AI không thấy) | "ai thêm AI vào Domain Admins" (4732), "Alice tạo khoá cho Bob" (T1098) |
| `dns_question_name` | `dns.question.name` | DIMENSION | chen vào `url_domain` | DGA / đường hầm DNS (T1071.004) — tách khỏi tên miền HTTP |
| `tls_server_name` | `tls.client.server_name` | DIMENSION | chen vào `url_domain` | đích HTTPS (SNI) mà không giải mã |
| `registry_path` | `registry.path` | TEXT (chỉ lọc) | `extra_fields` | khoá Run / Services — bám trụ (T1547.001) |
| `cloud_account_id` | `cloud.account.id` | DIMENSION | `user_domain` (sai nghĩa) | hành động ở tài khoản AWS lạ |
| `cloud_region` | `cloud.region` | DIMENSION | `extra_fields` | tạo máy ở vùng chưa từng dùng (đào tiền ảo) |

Mẫu điền cột mới: Windows Security (người bị tác động; nhóm 4728/4732/4756 lấy từ
`MemberName` — `TargetUserName` ở đó là TÊN NHÓM), Sysmon (DNS 22, registry 12/13/14), Suricata
(SNI bỏ dấu chấm cuối như Elastic), Zeek, FortiGate (`qname`, `sni`), CloudTrail, auditd
(tài khoản bị tạo / xoá / đổi mật khẩu). `url_domain` giờ chỉ còn tên miền HTTP.

Đo so với Elastic (B9), các trường mới:

| Trường | Mẫu | Elastic có | Phủ | Đúng |
|---|---|---|---|---|
| `user.target.name` | windows_security / aws_cloudtrail / linux_auditd | 4 / 2 / 8 | 100% | 100% |
| `dns.question.name` | sysmon / suricata / fortigate / zeek | 157 / 14 / 6 / 5 | 100% | 100% |
| `tls.client.server_name` | suricata / fortigate / aws_cloudtrail | 6 / 2 / 2 | 100% | 100% |
| `registry.path` | sysmon | 11 | 100% | 100% |
| `cloud.account.id`, `cloud.region` | aws_cloudtrail | 10 | 100% | 100% |

Tổng 15 mẫu · 1.341 bản ghi: M1 99,5% · M2 96,8% · M3 97,2% (trước B12: 96,7% / 97,1%).

### `source_ip` / `destination_ip`: IPv4 → IPv6

Trước: IPv6 (Office 365, Entra, Sysmon, máy chủ dual-stack) ra **NULL** ở cột IP — chỉ còn ở
`source_address` (META, AI không thấy), không vào bảng gold, không lên dashboard, không vào
phát hiện T1110/T1046.

| Chỗ | Sửa |
|---|---|
| `schema.py` | `Nullable(IPv6)`; `Column.is_ip`; `ip_sql(col)` = `replaceRegexpOne(toString(col), '^::ffff:', '')` — IPv4 hiện `10.0.0.5`, không phải `::ffff:10.0.0.5` |
| Bộ máy nạp | kiểu ép `ip` (cả hai họ); mẫu cũ ghi `type: ipv4` tự thành `ip` — không còn vứt IPv6 |
| `compiler.py` (AI) | đọc IP qua `ip_sql`; `eq`/`in` dùng `toIPv6(...)`; `cidr` chạy trên chữ đã bỏ `::ffff:` (không thì `10.0.0.0/8` không khớp) |
| `guardrail.py` | cho phép `toIPv6`, `IPv6NumToString`, `replaceRegexpOne` |
| `executor.py` | ô kết quả `::ffff:a.b.c.d` quy về IPv4 — trang sự kiện / drilldown / `SELECT *` hiện như cũ |
| Dashboard, trang sự kiện | `ip_sql`; loại loopback gồm cả `::1` |
| Bảng gold (`04_gold.sql`) | khoá `source_ip IPv6`, `uniq(IPv6)`; view `v_*` đưa ra chữ như cũ — AI / phát hiện không phải đổi gì |
| `06_ingest_v2.sql` | bỏ `IPv4NumToString` (CSDL mới chạy 06 khi cột đã là IPv6) |
| View ECS | 6 trường mới; `soc.source_ip_v4` → `soc.source_ip_typed` |

### Nâng CSDL đang chạy

```bash
docker exec -w /app -e PYTHONPATH=/app ai-event-search-backend /app/.venv/bin/python scripts/migrate_b12.py
```

(thư mục `scripts/` không được mount vào container — `docker cp` vào trước, hoặc chạy từ máy
có `.venv` trỏ tới ClickHouse.) Các bước: gỡ `mv_*` → `08_b12_columns_ipv6.sql` (thêm cột,
`MODIFY COLUMN` sang IPv6 — chỉ mục bloom_filter giữ nguyên, lấp IPv6 cũ từ `source_address`)
→ dựng lại 3 bảng gold (khoá sắp xếp có `source_ip` nên không ALTER kiểu được) và **nạp bù từ
bảng chính** → `05_grants.sql` → `07_ecs_view.sql`. Chạy lại vô hại.

Đã chạy trên ClickHouse local. Phát hiện kèm: bảng gold cũ **lệch** bảng chính (vd. IP
`198.51.100.77`: gold 8 lần thất bại, bảng chính 3 — dòng đã xoá khỏi bảng chính nhưng MV không
xoá theo). Gold dựng lại khớp đúng bảng chính.

### Kiểm trên CSDL thật (nguồn thử `b12_demo`, đã dọn)

- Nạp Windows 4625 từ `2001:db8:dead::66` và `::ffff:198.51.100.200`, 4732 "alice thêm Eve":
  bảng chính có IPv6; `v_auth_1m` đếm 6 lần thất bại cho IPv6 (trước B12: không có dòng nào).
- AI (tài khoản `soc_ai_acme`): top IP + lọc `cidr 2001:db8::/32` ra đúng; lọc dải IPv4 vẫn đúng.
- Dashboard `top`: `2001:db8:dead::66`, `198.51.100.200` (không có `::ffff:`).
- `soc.ecs_events`: `user.name=alice`, `user.target.name=eve`, `related.user=[alice, eve]`.
- Row policy trên bảng gold dựng lại: acme chỉ thấy acme, globex chỉ thấy globex.

Kiểm chứng tự động: `tests/test_b12.py` (14 test). Toàn bộ: 403 đạt, 4 lỗi có sẵn từ trước
(test_api ×3, test_security_agent ×1 — ngoài module nạp).

Chưa làm: `group.name` (4732 tên nhóm vẫn ở `extra_fields`); `source_address` /
`destination_address` giờ trùng thông tin với cột IP, giữ lại cho view ECS và dữ liệu cũ.

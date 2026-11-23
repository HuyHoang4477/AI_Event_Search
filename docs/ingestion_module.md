# Module nạp dữ liệu — mô tả đầy đủ

> Tài liệu này viết cho người chưa đọc code. Thuật ngữ được giải thích ngay chỗ
> dùng lần đầu.
>
> Cập nhật: 23/11/2026 (v2, B0–B14 — xem [plan_ingestion_v2.md](plan_ingestion_v2.md))
>
> Vai trò từng file: [architecture.md](architecture.md) mục 6.
> Phần AI và điều tra: [ai_module.md](ai_module.md).

---

## 1. Module này giải quyết việc gì

Mỗi hãng ghi log một kiểu. Cùng một sự việc — *"tài khoản alice đăng nhập hỏng
từ máy 203.0.113.45"* — ba hệ thống ghi thành ba dạng hoàn toàn khác nhau:

```
Linux    Mar  7 03:12:41 mail sshd[24187]: Failed password for alice from 203.0.113.45 port 41928 ssh2
Windows  {"EventCode":"4625","TargetUserName":"alice","IpAddress":"203.0.113.45","Status":"0xC000006D"}
pfSense  <134>filterlog: 5,,,1000000103,em0,match,block,in,4,0x0,,64,tcp,203.0.113.45,10.0.0.5
```

Nếu để nguyên như vậy thì mỗi câu hỏi phải viết ba lần, và câu hỏi *"máy nào bị
dò mật khẩu nhiều nhất"* không trả lời được vì không có khái niệm chung nào để
gom nhóm.

**Module này đưa cả ba về cùng một bộ 65 cột.** Sau đó một câu SQL chạy được
trên cả ba, và toàn bộ phần AI ở [ai_module.md](ai_module.md) mới có nền để
đứng.

### Tóm tắt: giờ làm được gì

| Việc | Làm được | Ở đâu |
|---|---|---|
| Đường vào | tải file (text, JSON/JSONL, CSV/TSV, XML, `.evtx`), kéo từ CSDL có sẵn, collector gửi liên tục | `upload.py`, `routes_ingest.py`, [collector_module.md](collector_module.md) |
| Tự nhận dạng định dạng | syslog BSD / RFC 5424 / ISO, CEF, LEEF, `k=v`, Apache/Nginx, JSON lồng 8 tầng + vỏ bọc `{"Records": [...]}`, XML, CSV có/không tiêu đề, log nhiều dòng | `mapping/detect.py` |
| Đọc giờ | ISO, epoch tự đoán đơn vị (s/ms/µs/ns), syslog không ghi năm, strptime tuỳ ý, múi giờ | `mapping/timeparse.py` |
| Mẫu dựng sẵn | 15 mẫu (mục 7) chọn tự động theo điểm khớp trên chính file tải lên | `mappings/templates/`, `mapping/templates.py` |
| Log chưa có mẫu | suy ra regex tất định từ các dòng log; AI chỉ đề xuất, đề xuất bị kiểm | `mapping/infer.py`, `POST /api/mapping/infer-pattern` |
| Ánh xạ trên giao diện | gợi ý theo 210 tên trường; `derive` (k=v, regex, JSON, bỏ tiền tố, CSV), ghép trường, `fallback`, điều kiện `when`; xem trước bằng chính bộ máy nạp | `ingest/page.jsx`, `derive-editor.jsx`, `mapping-table.jsx` |
| Chạy thử | tỉ lệ bóc, lỗi ép kiểu kèm ví dụ, 5 phép kiểm chất lượng, lệch so với các lần nạp trước | `pipeline.ingest(dry_run=True)` |
| Bộ cột | 65 cột, IP kiểu IPv6 (cả IPv4 lẫn IPv6), người bị tác động, DNS, SNI, registry, đám mây | `schema.py` |
| Truy vấn tên ECS | view `soc.ecs_events` (66 trường ECS), giữ row policy | `ecs.py`, `07_ecs_view.sql` |
| Đo độ đúng | so với đầu ra ECS của Elastic: bóc 99,5% · phủ 96,8% · đúng 97,2% (1.341 bản ghi) | `coverage.py`, `scripts/ecs_accuracy.py` |
| Sức khoẻ nguồn | tỉ lệ bóc tụt, cột rỗng dần, agent sống mà hết sự kiện | `health.py`, dashboard |

Giới hạn hiện tại:

- File > 20 MB chưa nạp theo luồng; collector chưa tự chọn mẫu.
- Chưa có mẫu CrowdStrike / Defender; tên nhóm (4732) vẫn ở `extra_fields`.
- Log **chưa có mẫu**: YAML nháp tự sinh chỉ đổi tên trường, chưa chuẩn hoá giá trị —
  ví dụ CEF ra `network_transport = TCP` (phải là `tcp`), mức nghiêm trọng dạng số `3`,
  `observer_type = endpoint` cho tường lửa, `event_category` / `event_outcome` trống. Người
  dùng sửa ở bảng ánh xạ (phép `lower`, bảng tra), rồi lưu thành mẫu để lần sau khỏi sửa.

---

## 2. Nguyên tắc cứng: AI thiết kế quy tắc, không thực thi quy tắc

```
   Lúc soạn quy tắc (một lần)         Lúc nạp dữ liệu (hàng triệu dòng)
   ┌──────────────────────┐           ┌──────────────────────────────┐
   │  AI gợi ý ánh xạ     │           │  Đọc YAML → áp quy tắc       │
   │  Người xem và duyệt  │ ──YAML──▶ │  KHÔNG có AI ở đây           │
   └──────────────────────┘           └──────────────────────────────┘
```

Bốn lý do, và đây là quy tắc không thương lượng:

1. **Kết quả phải lặp lại được.** Cùng một dòng log, chạy 100 lần phải ra 100
   kết quả giống hệt. AI không đảm bảo điều đó.
2. **Không ai trả nổi tiền gọi AI cho 2 triệu dòng mỗi ngày**, và cũng không
   đợi nổi.
3. **Log thô không được rời khỏi hệ thống.** Nếu bộ chuẩn hoá gọi AI thì mỗi
   dòng log đi ra ngoài — phá huỷ luận điểm chính của cả đề tài.
4. **Sai thì sửa được.** Lỗi nằm trong một file YAML đọc được, so sánh phiên
   bản được. Không phải trong một mô hình hộp đen.

Câu để viết vào báo cáo: *AI tham gia vào **giai đoạn thiết kế** của quy trình
nạp dữ liệu, không tham gia vào **giai đoạn thực thi**. Quy tắc ánh xạ là một
tài liệu do con người duyệt, có đánh số phiên bản, và việc chuẩn hoá là một
phép biến đổi tất định.*

---

## 3. Ba đường vào, một đường ống

> Ngoài ba đường dưới đây còn có **collector** — agent cài trên máy Linux/Windows gửi log liên tục
> qua `/api/collectors/batch`, đi qua cùng `pipeline.ingest`. Xem [collector_module.md](collector_module.md).

```
┌─────────────┐  ┌──────────────┐  ┌────────────────────┐
│ Dòng lệnh   │  │ Tải file lên │  │ Nối CSDL có sẵn    │
│ (nạp hàng   │  │ (khách tự    │  │ (kéo về rồi ánh xạ)│
│  loạt)      │  │  làm trên web)│  │                    │
└──────┬──────┘  └───────┬──────┘  └─────────┬──────────┘
       └─────────────────┼───────────────────┘
                         ▼
          app/data/pipeline.py::ingest()
          ├─ áp quy tắc ánh xạ
          ├─ kiểm chất lượng
          ├─ xoá phân vùng cũ (nạp lại không nhân đôi)
          ├─ ghi soc_unified_events + event_raw
          ├─ MV tự cập nhật 3 bảng đếm sẵn
          └─ ghi nhật ký vào PostgreSQL
```

**Vì sao phải là một hàm duy nhất:** ban đầu chỉ có đường dòng lệnh. Khi thêm
đường web, viết lại logic nạp là tạo ra hai đường code làm cùng một việc — và
khi chúng lệch nhau, **đường lỏng hơn mới là đường thật**. Gom về một hàm thì
mọi phép kiểm chất lượng, mọi chốt idempotent áp cho cả ba đường.

### Vì sao nối CSDL là "kéo về" chứ không "truy vấn thẳng"

ClickHouse có hàm bảng `postgresql()`, `mysql()`, `url()` đọc được CSDL ngoài
ngay trong một câu SELECT. Nghe tiện, nhưng:

1. **Chính những hàm đó đã bị bộ kiểm duyệt lớp 2 cấm**, vì chúng là đường gọi
   ra mạng ngoài từ bên trong một câu truy vấn. Mở lại cho tiện là tự phá rào
   của mình.
2. **Không có danh mục cột.** Toàn bộ luận điểm an toàn dựa vào việc biết cột
   nào gom nhóm được, cột nào chỉ lọc được. Truy vấn thẳng sang một CSDL lạ thì
   không có thông tin đó, nên không cưỡng chế được luật chỉ-trả-số-tổng-hợp.

Kéo về rồi ánh xạ thì dữ liệu của khách đi qua **đúng cùng một đường** với mọi
nguồn khác.

---

## 4. Quy tắc ánh xạ trông như thế nào

Mỗi nguồn là một file YAML. Đây là file thật đang chạy cho log SSH
(`mappings/sources/sshd_auth.yaml`), rút gọn:

```yaml
id: sshd_auth
version: 1
display_name: "Đăng nhập SSH Linux (auth.log)"
observer: {vendor: OpenSSH, product: sshd, type: endpoint}

# ── Bước 1: bóc dòng text thành trường thô ──
parse:
  format: text            # text | jsonl | csv | tsv
  patterns:               # DANH SÁCH — thử lần lượt tới khi khớp
    - name: ssh_password_result
      regex: '^(?P<syslog_ts>\w{3}\s+\d+\s+\d{2}:\d{2}:\d{2})\s+(?P<host>\S+)\s+sshd\[(?P<pid>\d+)\]:\s+(?P<result>Failed|Accepted)\s+password\s+for\s+(?P<invalid>invalid\s+user\s+)?(?P<user>\S+)\s+from\s+(?P<src_ip>\S+)\s+port\s+(?P<src_port>\d+)'
    - name: ssh_invalid_user
      regex: '...'
  on_no_match: keep_unparsed    # giữ lại để soi, KHÔNG vứt im lặng

# ── Bước 2: ánh xạ trường thô sang cột chung ──
map:
  timestamp:
    from: syslog_ts
    parse: syslog_bsd           # "Mar  7 03:12:41" — không có năm
    year_hint: from_filename    # nên phải suy ra từ ngoài
    type: datetime

  host_name:   {from: host, transform: [lower], type: str}
  user_name:   {from: user, transform: [lower, strip_domain], type: str}
  source_ip:   {from: src_ip, type: ipv4}
  source_port: {from: src_port, type: uint16}

  event_category: {const: authentication}
  network_protocol: {const: ssh}

  event_outcome:
    rules:
      - when: {field: result, op: eq, value: Failed}
        then: failure
      - when: {field: result, op: eq, value: Accepted}
        then: success
      - then: ""

  message: {from: _raw, type: str}

# ── Bước 3: trường thô chưa dùng đi đâu ──
extra_fields: {mode: rest, prefix: "sshd."}

# ── Bước 4: cách sinh mã sự kiện ──
event_id:
  strategy: hash
  fields: [timestamp, host_name, source_ip, source_port, user_name, event_action]

# ── Bước 5: kiểm chất lượng sau mỗi lần nạp ──
quality:
  - {check: parse_rate, threshold: 0.95, severity: error}
  - {check: not_null,   column: timestamp, threshold: 1.00, severity: error}
  - {check: fill_rate,  column: source_ip, threshold: 0.90, severity: warn}
  - {check: enum_closed, column: event_outcome,
     values: ["success", "failure", ""], severity: error}
```

### Tám phép biến đổi trên một cột

| Phép | Làm gì | Ví dụ |
|---|---|---|
| `from` | lấy thẳng (JSON lồng nhau dùng tên có dấu chấm) | `rule_name: {from: alert.signature}` |
| `const` | giá trị cố định | `event_category: {const: authentication}` |
| `lookup` | tra bảng đổi giá trị | `4625 → failure`, `4624 → success` |
| `rules` | if/else nhiều nhánh | xác định lý do đăng nhập hỏng |
| `transform` | `lower` · `upper` · `trim` · `strip_domain` · `basename` · `null_dash` | `transform: [lower]` |
| `parse` + `timezone` | đổi chuỗi sang ngày giờ (xem dưới) | `parse: "%Y-%m-%d %H:%M:%S", timezone: "+07:00"` |
| `type` | ép kiểu, lỗi thì để trống | `type: uint16` |
| `concat` | ghép nhiều trường | `timestamp: {concat: [date, "' '", time], parse: auto}` |

### Truy vấn bằng tên ECS — view `soc.ecs_events` (B8)

```sql
SELECT `source.ip`, count() FROM soc.ecs_events
WHERE `event.category` = 'authentication' AND `event.outcome` = 'failure'
GROUP BY `source.ip` ORDER BY count() DESC
```

Bảng tra sinh từ `app/data/ecs.py` (`GET /api/mapping/ecs`). Khái niệm không có trong ECS
nằm dưới `soc.*`. View là INVOKER: row policy từng khách hàng vẫn áp dụng.

### Đo độ đúng ECS (B9) — M1…M4

`scripts/ecs_accuracy.py` so với đầu ra ECS của Elastic trên 1.090 bản ghi test:
**phủ 96,7% · đúng 97,1%** (15 mẫu). Chi tiết từng mẫu và các khác biệt cố ý: plan v2 mục 9, 11.

### Log text chưa có mẫu (B10)

Không khớp mẫu nào → `app/data/mapping/infer.py` tự suy ra regex (giờ, mức log, [thread],
logger, chương_trình[pid]…), tự phát hiện log nhiều dòng. Nút "AI đặt tên trường có nghĩa
hơn" — kết quả AI chỉ được nhận khi chạy đúng trên chính mẫu.

### Làm trên giao diện (B11)

Bước 2 có mục "Bóc thêm trường · log nhiều dòng": thêm bước `derive`, đặt `multiline`,
bấm "Áp dụng" để thấy trường mới (máy chủ chạy chính bộ máy nạp trên mẫu —
`/api/mapping/preview-fields`). Trong ⚙ của mỗi cột: "Ghép thêm trường" (`concat`) và
"Trống thì lấy từ" (`fallback`). Không còn phải sửa YAML cho các việc này.

### `fallback` — một cột, nhiều cách lấy

```yaml
timestamp:
  from: eventtime            # FortiGate mới: epoch nano giây
  parse: epoch
  fallback:                  # FortiGate cũ: date + time + tz
    concat: [date, "'T'", time, tz]
    parse: iso8601
```

Nguồn chính rỗng hoặc không đọc/ép được thì thử `fallback`, lồng nhau tuỳ ý.

### Đọc giờ (v2) — `app/data/mapping/timeparse.py`

- `parse:` nhận tên có sẵn (`iso8601`, `syslog_bsd`, `epoch`, `epoch_ms`,
  `apache_clf`), **`auto`** (thử các dạng phổ biến: Cisco ASA, FortiGate, IIS,
  log4j, ctime…), hoặc **chuỗi strptime bất kỳ** (`"%Y/%m/%d %H:%M:%S"`).
- `auto` **cố ý không đoán** dạng `01/02/2026 10:00` (1/2 hay 2/1?) — gặp dạng đó
  phải khai strptime rõ ràng.
- `timezone:` (`UTC`, `+07:00`, `Asia/Ho_Chi_Minh`) chỉ áp cho giờ **không kèm múi**.
- Định dạng không có năm: ra tương lai quá 1 ngày thì lùi một năm (log tháng 12
  nạp vào tháng 1).
- `epoch` tự nhận đơn vị theo số chữ số: 10 giây · 13 ms · 16 µs · 19 ns.
- Bản ghi **không đọc được giờ** không nạp được (khoá phân vùng) — nó vào danh
  sách "không bóc được" kèm lý do, và ngưỡng `parse_rate` quyết định có nạp phần
  còn lại hay không. Một dòng rác không còn chặn cả file.
- Bước dò và bộ máy nạp dùng **chung** module này — định dạng được đề xuất chắc
  chắn đọc được lúc nạp.

### Bước `derive` (v2) — trích trường từ trường

Chạy sau khi bóc, trước `map`. Trường sinh ra không đè trường đã có.

```yaml
derive:
  - {from: Hashes, kv: {pair_sep: ","}, prefix: "hash."}     # Sysmon -> hash.SHA256
  - {from: msg, regex: 'rhost=(?P<rhost>\S+)'}               # nhóm có tên -> trường
  - {from: requestParameters, json: true, prefix: "req."}   # chuỗi JSON -> trường
  - {from: "winlog.event_data.", unprefix: true}            # bỏ tiền tố: một tên cho mọi nguồn
  - from: csv                                                # CSV theo vị trí (PAN-OS)
    when: "log_type == TRAFFIC"                              # chỉ chạy khi điều kiện đúng
    csv: {names: [_, receive_time, serial, type, ...]}       # "_" = bỏ cột
```

### Bóc dòng text (v2)

| Mẫu tự dò | Ví dụ |
|---|---|
| `cef`, `leef` | ArcSight, QRadar |
| `syslog_rfc5424` | `<34>1 2026-11-21T10:00:00Z host app 123 ID47 [sd] msg` |
| `syslog_bsd` (có/không `<PRI>`) | `<38>Nov 21 10:00:00 host sshd[1]: …` |
| `syslog_iso` | rsyslog: `2026-11-21T10:00:00+07:00 host sshd[1]: …` |
| `kv_line` | FortiGate: `date=… time=… devname="FGT 60F" srcip=…` |
| `apache_combined`, `apache_common`, `iso_kv` | |

- `kv_sep: quoted` — giá trị có dấu cách nằm trong ngoặc kép.
- Phần `msg` có `k=v` (PAM, nhiều daemon) → bản nháp tự thêm `derive: kv`.
- Log nhiều dòng (stack trace): `parse.multiline: {start: '^\d{4}-\d{2}-\d{2}'}`.

### IP (v2)

- `::ffff:10.0.0.5` được quy về IPv4 `10.0.0.5`.
- Từ B12 `source_ip`/`destination_ip` là kiểu **IPv6** — chứa cả IPv4 (lưu dạng
  `::ffff:a.b.c.d`) lẫn IPv6. Đọc ra chữ luôn qua `schema.ip_sql()` để IPv4 hiện `10.0.0.5`;
  so sánh bằng `toIPv6('10.0.0.5')`. `source_address`/`destination_address` (chuỗi) vẫn được
  điền như trước.

### Năm phép kiểm chất lượng

| Phép | Kiểm gì |
|---|---|
| `parse_rate` | bao nhiêu % dòng bóc tách được |
| `not_null` | cột này có bao giờ trống không |
| `fill_rate` | cột này lấp được bao nhiêu % |
| `enum_closed` | giá trị có nằm trong danh sách cho phép không |
| `unique` | có dòng nào trùng `event_id` không |

Mức `error` thì chặn nạp; mức `warn` thì vẫn nạp nhưng ghi lại vào `dq_results`.

### Điều kiện là đối tượng, không phải chuỗi cho `eval`

```yaml
when: {field: result, op: eq, value: Failed}      # ĐÚNG — có cấu trúc
when: "result == 'Failed'"                        # cũng nhận, nhưng được
                                                  # PHÂN TÍCH, không eval
```

Dạng chuỗi ngắn được hỗ trợ cho dễ viết tay, nhưng nó đi qua một bộ phân tích
nhỏ (`parse_condition()`), **không bao giờ đi qua `eval()`**. Một file quy tắc
là dữ liệu do khách hàng cung cấp — chạy `eval` trên nó là mở cửa thực thi mã
tuỳ ý.

---

## 5. Khách hàng tự định nghĩa quy tắc như thế nào

Ba bước trên web, ở `/ingest`.

### Bước 1 — Chọn nguồn

Hai tab: **Tải file lên** hoặc **Nối cơ sở dữ liệu có sẵn**.

Hệ thống tự dò định dạng (`app/data/mapping/detect.py`) và trả về: danh sách
trường, kiểu đoán được, **tỉ lệ có giá trị**, và **3 giá trị mẫu thật** cho mỗi
trường.

Ba giá trị mẫu quan trọng hơn vẻ ngoài của nó: không có chúng thì người dùng
phải đoán `Status` là gì — mã lỗi hay chuỗi `success/failure`. Nhìn thấy
`0xC000006D` là biết ngay.

### Bước 2 — Ánh xạ

Bảng hai cột (`mapping-table.jsx`):

```
┌─ trường trong log của bạn ────────┬─ cột chuẩn ──────────────────┐
│ TargetUserName                    │ [user_name          ▾] [⚙]   │
│ str · 98% có giá trị              │  AI · cao                    │
│ alice · bob · svc_backup          │                              │
├───────────────────────────────────┼──────────────────────────────┤
│ IpAddress                         │ [source_ip          ▾] [⚙]   │
│ str · 94% có giá trị              │  luật · cao                  │
│ 203.0.113.45 · 10.0.0.8           │                              │
├───────────────────────────────────┼──────────────────────────────┤
│ LmPackageName                     │ [— bỏ qua —         ▾]       │
│ str · 12% có giá trị              │                              │
└───────────────────────────────────┴──────────────────────────────┘
```

**Vì sao hộp chọn chứ không kéo-thả:** có 50 cột đích. Kéo-thả bắt người dùng
cuộn tìm và không gõ lọc được; hộp chọn thì gõ hai chữ là ra. Trên màn hình nhỏ
kéo-thả gần như không dùng được.

**Trường không ánh xạ thì không mất.** Nó tự rơi vào `extra_fields`, vẫn truy
vấn được, chỉ chậm hơn cột thật. Bảng nói rõ điều đó để người dùng không thấy
bắt buộc phải ánh xạ hết — và thực tế không nguồn nào lấp quá một nửa 65 cột.

Nút ⚙ mở phần nâng cao: định dạng giờ, biến đổi, đổi giá trị.

### Bước 3 — Chạy thử rồi nạp

**Chạy thử** (`/api/ingest/dry-run`) không ghi gì, chỉ trả về: bảng trước/sau
trên 100 dòng đầu, tỉ lệ bóc tách, và kết quả từng phép kiểm chất lượng.

**Nạp thật** (`/api/ingest/commit`) ghi vào ClickHouse và ghi nhật ký vào
PostgreSQL.

---

## 6. AI gợi ý ánh xạ

`POST /api/mapping/propose`. AI nhận đúng ba thứ:

- **tên trường** của nguồn mới (`TargetUserName`, `IpAddress`, `LogonType`…)
- **3 giá trị mẫu** cho mỗi trường
- **danh sách cột chuẩn** kèm mô tả

Nó **không** thấy toàn bộ dữ liệu, không thấy log của khách hàng khác, và **nó
chỉ đề xuất** — người dùng bấm nhận từng gợi ý một.

Giao diện phân biệt rõ nguồn gốc gợi ý:

| Chip | Nghĩa |
|---|---|
| `luật · cao` | khớp với 169 tên cột biết trước (`src_ip` → `source_ip`) |
| `AI · cao` | AI đề xuất, hai dấu hiệu trở lên cùng chỉ một hướng |
| `AI · vừa` / `AI · thấp` | AI đề xuất, nên xem kỹ |

Phân biệt này không phải để trang trí. Gợi ý từ luật là tất định và kiểm chứng
được; gợi ý từ AI thì không. Trộn chung hai loại rồi gọi tất cả là "gợi ý" là
làm mờ đúng thứ người dùng cần biết để quyết định xem kỹ hay bấm nhanh.

---

## 7. Quy tắc sống lâu dài và dùng lại được

### Lưu ở đâu

Quy tắc là **một bản ghi trong PostgreSQL** (`mapping_rules`), có đánh số phiên
bản, không phải một thao tác dùng một lần.

```sql
CREATE UNIQUE INDEX one_approved_rule_per_source
    ON mapping_rules (source_id) WHERE status = 'approved';
```

Chỉ mục có điều kiện này buộc mỗi nguồn chỉ có **đúng một** quy tắc đang hiệu
lực. Đây là loại ràng buộc mà ClickHouse **không làm được**, và là ví dụ cụ thể
cho việc vì sao hệ thống dùng hai cơ sở dữ liệu.

Trường `proposed_by` phân biệt `'ai:...'` với `'user:...'` — truy được quy tắc
nào do AI đề xuất, phục vụ phần đánh giá *"AI đề xuất ánh xạ đúng bao nhiêu %"*.

### Dùng lại cho nhiều nguồn: thư viện mẫu

Bảng `mapping_templates` + `GET/POST/DELETE /api/mapping/templates`.

Mô hình quan hệ:

```
tenants (acme)
  └── data_sources (sshd_auth) ──1:1── mapping_rules (sshd_auth v3)
        ├── collectors  mail-01:/var/log/auth.log    → 1,2 triệu sự kiện
        ├── collectors  web-01:/var/log/auth.log     →   340 nghìn
        └── ... 48 máy nữa
```

**Một file YAML dùng cho cả 50 máy**, vì định dạng `auth.log` giống nhau trên
mọi máy Linux; chỉ khác nội dung. Thêm máy thứ 51 là thêm một dòng vào bảng
`collectors`, không phải viết quy tắc mới.

Điểm này đáng nói trong báo cáo: **chi phí thêm một máy là O(1), chi phí thêm
một loại log là O(1).** Một hệ thống dùng parser viết cứng bằng code không có
tính chất đó.

### Hai mươi mẫu dựng sẵn

`app/data/seed_templates.py` nạp (`mappings/sources/` + `mappings/templates/`):

| Mẫu | Dùng để | Kiểm trên log thật |
|---|---|---|
| **Mẫu trắng có chú thích** | học cú pháp — mỗi mục có một dòng giải thích | |
| `sshd_auth` | log đăng nhập Linux | dữ liệu demo |
| `winsec_logon` | Windows Security 4624/4625 | dữ liệu demo |
| `apache_access` | log truy cập web | dữ liệu demo |
| `pfsense_fw` | log tường lửa | dữ liệu demo |
| `fortigate` | Fortinet FortiGate (FortiOS 5→7) | 98,6% |
| `cisco_asa` | Cisco ASA / FTD | 99,2% |
| `sysmon` | Sysmon qua Winlogbeat / NXLog | 100% |
| `aws_cloudtrail` | AWS CloudTrail (S3 / JSONL) | 100% |
| `windows_security` | Windows Security — Winlogbeat / NXLog / XML / **.evtx** | 97,4% |
| `suricata_eve` | Suricata EVE JSON | 100% |
| `zeek_json` | Zeek conn / dns / http JSON | 100% |
| `paloalto` | Palo Alto PAN-OS syslog CSV | 100% |
| `linux_auditd` | Linux auditd (thô / enriched) | đúng ECS 100% |
| `iis_w3c` | IIS / Exchange W3C, mọi bố cục cột | đúng ECS 100% |
| `nginx_access` | Nginx combined + X-Forwarded-For | đúng ECS 100% |
| `entra_signin` | Microsoft Entra ID sign-in (Event Hub / Graph) | đúng ECS 100% |
| `o365_audit` | Microsoft 365 Unified Audit Log | đúng ECS 99,8% |
| `okta_system` | Okta System Log | đúng ECS 100% |
| `k8s_audit` | Kubernetes audit (gốc / AKS / GKE) | đúng ECS 100% |

Kiểm lại trên log thật: `bash scripts/fetch_vendor_samples.sh && uv run python scripts/eval_templates.py`.

**Tự nhận diện:** `/api/ingest/analyze` chạy từng mẫu trên đoạn mẫu của file
(`app/data/mapping/templates.py`, tất định, không gọi AI) và trả `template_matches`.
Giao diện hiện "File này khớp mẫu dựng sẵn" — bấm là nạp YAML của mẫu.

Bốn mẫu sau **là quy tắc đang chạy thật**, không phải ví dụ dựng riêng. Ví dụ
viết riêng cho tài liệu thì hay lệch khỏi code; ví dụ lấy từ hệ thống đang chạy
thì không lệch được.

---

## 8. Nạp lại nhiều lần không nhân đôi dữ liệu

Hai cơ chế:

**1. `event_id` băm từ nội dung.** Cùng một dòng log luôn ra cùng một mã, bất
kể đi đường nào.

⚠️ `event_id` **không** băm `collector_id`. Nếu băm, thì cùng một dòng log đến
qua hai đường — gửi thẳng và gửi qua máy trung gian syslog — sẽ ra hai mã khác
nhau và không khử trùng được.

**2. Nạp lại là xoá phân vùng rồi ghi lại**, không phải thêm chồng lên. Khoá
phân vùng là `(tenant_id, source_system, toYYYYMM(timestamp))`, nên nạp lại một
nguồn không đụng nguồn khác.

---

## 9. Ba cái bẫy đã làm hỏng dữ liệu một cách im lặng

Cả hai đều là loại lỗi **không báo gì cả** — ghi lại vì chúng tốn nhiều thời
gian nhất.

### Bẫy 1 — `re.VERBOSE` bỏ qua mọi dấu cách

Quy tắc viết regex nhiều dòng cho dễ đọc. Python cần cờ `re.VERBOSE` để chấp
nhận xuống dòng — nhưng cờ đó **cũng bỏ luôn mọi dấu cách trong mẫu**. Regex
thử riêng thì khớp; cho vào hệ thống thì 0%, và báo cáo chỉ nói *"bóc được
0%"* — không gợi ý gì về nguyên nhân.

**Cách sửa:** regex một dòng không bật VERBOSE. Regex nhiều dòng mà chứa dấu
cách thật thì **báo lỗi ngay lúc đọc file**, kèm chỉ dẫn thay bằng `\s+`.

### Bẫy 2 — `parse:` mà quên `type: datetime`

```yaml
timestamp: {from: ts, parse: iso8601}              # THIẾU type: datetime
```

Hậu quả dây chuyền: `timestamp` vẫn là chuỗi → khoá phân vùng không dựng được →
`DROP PARTITION` không xoá gì → **mỗi lần nạp lại là dữ liệu nhân đôi**. Không
có lỗi nào được ném ra ở bất kỳ khâu nào.

**Cách sửa ở hai chỗ:** `parse:` tự kéo theo `type: datetime`; và đường ống từ
chối thẳng nếu cột `timestamp` không phải kiểu ngày giờ.

### Bẫy 3 — hai đường code làm cùng một việc

Mục 3 ở trên nói "một đường ống duy nhất". **Lúc viết câu đó nó chưa đúng:**
`load.py` vẫn giữ một bản sao riêng của toàn bộ logic ghi — xoá phân vùng, chèn
vào hai bảng, ghi nhật ký. Hai bản dần lệch nhau và đẻ ra **hai** lỗi im lặng
cùng lúc:

| | Bản ở `pipeline.py` | Bản ở `load.py` | Hậu quả |
|---|---|---|---|
| xoá phân vùng `event_raw` | có | **không** | nạp lại 5 lần → `event_raw` có 5 bản của mỗi `event_id` |
| `to_utc()` giữ múi giờ | **không** | có | cùng file log, đường web lệch **7 tiếng** so với dòng lệnh |

Chú ý chiều của hai dòng: **mỗi bản sao đúng ở một chỗ và sai ở chỗ kia.** Một
bản sửa lỗi A rồi, bản kia sửa lỗi B rồi, và không ai để ý là chúng khác nhau.

Không có lỗi nào được ném ra. Trang tra cứu vẫn trông bình thường vì nó lọc
theo `event_id`. Chỉ lộ ra khi đếm:

```sql
SELECT count(), uniqExact(event_id) FROM soc.event_raw;
-- 2185 / 437   ← nhân 5 lần
```

**Cách sửa không phải vá thêm một dòng vào bản sao, mà là xoá bản sao đi.**
Nay `load.py::run_one` chỉ còn lo phần dòng lệnh (đọc file, in tiến độ) và gọi
`pipeline.ingest()`; bốn hàm dùng chung (`to_utc`, `to_row_tuple`,
`partitions_of`, `INSERT_COLUMNS`) chỉ còn một nơi định nghĩa.

**Bài học chung của cả ba:** *một tính năng trông như đang chạy nhưng không
chạy thì nguy hiểm hơn một tính năng hỏng hẳn.* Cả ba chỉ lộ ra khi đếm dòng
trong ClickHouse và thấy con số không khớp.

### Bẫy 4 — bước dò và bước nạp bóc dữ liệu khác nhau (sửa ở v2)

Cùng một họ lỗi với bẫy 3, tìm ra khi rà soát v2. Bước dò cho người dùng
**thấy** một trường, người dùng ánh xạ nó, nhưng lúc nạp trường đó không tồn tại
→ cột ra rỗng, không lỗi nào được báo:

| Chỗ lệch | Bước dò | Bước nạp (trước v2) |
|---|---|---|
| JSON lồng nhau (`alert.signature`) | trải phẳng | **không** trải phẳng; `extra_fields` chứa repr Python |
| `k=v` trong `msg` của syslog | bóc | **không** bóc |
| CEF/LEEF qua web (`build-yaml`) | bung `src`, `dst`… | YAML **không** có `kv_fields` |
| CSV/TSV/XML qua web | nhận đúng định dạng | giao diện gửi `"text"` → dựng YAML hỏng |

**Cách sửa:** bước dò và bước nạp gọi **cùng một hàm** (`engine.flatten`,
`engine.split_kv`, `timeparse`); `/api/ingest/analyze` trả đủ mọi thứ bước dò đã
dùng (`pattern_regex`, `delimiter`, `kv_fields`, `kv_sep`, `derive_kv_from`) để
`build-yaml` dựng lại đúng. Test `tests/test_ingest_v2.py` chạy đường web từ đầu
đến cuối cho CEF, CSV, XML, FortiGate.

---

## 10. Nhật ký: mỗi lần nạp đều ghi lại

`app/data/registry.py` ghi vào PostgreSQL sau mỗi mẻ:

| Bảng | Nội dung |
|---|---|
| `data_sources` | nguồn nào đang có |
| `mapping_rules` | quy tắc nào, phiên bản mấy, ai duyệt |
| `ingest_jobs` | mẻ nào, bao nhiêu dòng vào/ra, tỉ lệ bóc tách |
| `dq_results` | từng phép kiểm chất lượng đạt hay không |
| `collectors` | nơi gửi log + lần cuối thấy dữ liệu |

**Mọi hàm trong `registry.py` đều nuốt lỗi và chỉ cảnh báo một lần.** Ghi nhật
ký là việc phụ; nếu PostgreSQL trục trặc thì việc nạp dữ liệu vẫn phải chạy.
Ngược lại mới là thiết kế sai — mất khả năng nạp log vì không ghi được nhật ký
là đánh đổi tồi.

Xem qua API: `GET /api/sources`, `/api/ingest/jobs`,
`/api/ingest/jobs/{id}/quality`.

> **Lợi ích kèm theo:** có `collectors.last_event_at` thì phát hiện **nguồn log
> im lặng** gần như miễn phí. Một máy chủ đột ngột ngừng gửi log là một cảnh
> báo an ninh, không phải sự cố vận hành — kẻ tấn công tắt ghi log là kỹ thuật
> **T1562.001 Impair Defenses**. Đề tài giới hạn 3 kỹ thuật nên không đưa vào
> phạm vi chính, nhưng đây là hướng mở rộng có giá trị.

---

## 11. Bộ 65 cột — và vì sao chỉ chừng đó

Bộ cột khai báo **một lần** trong `app/data/schema.py`, rồi *sinh ra* mọi thứ
khác: DDL ClickHouse, danh mục cột cho AI, bảng độ phủ. Danh sách đầy đủ xem
[architecture.md](architecture.md); ở đây chỉ nói vì sao chừng đó.

| Chuẩn | Số trường |
|---|---|
| ECS (Elastic) đầy đủ | ~2.000, nhưng hệ thống thật chỉ dùng 50–100 |
| Splunk CIM | mỗi mô hình 20–50 |
| OCSF | ~40 bắt buộc + phần mở rộng |
| **Của chúng ta** | **59 có kiểu** + phần mở rộng không giới hạn |

Mỗi cột thêm vào là một cột AI phải đọc trong danh mục, phải giải thích trong
prompt, và có thể chọn nhầm. Mà 90% sẽ trống với hầu hết nguồn.

**Nhưng không trường nào bị mất** — ba tầng:

```
Tầng 1 — CỘT CÓ KIỂU (59)      Truy vấn nhanh. AI dùng được 44. Có chỉ mục.
   ↑ đề bạt khi dùng nhiều
Tầng 2 — extra_fields (Map)    Truy vấn được, chậm hơn. AI KHÔNG thấy.
Tầng 3 — event_raw (bảng riêng) Nguyên bản. soc_ai không được cấp quyền đọc.
```

**Đường đề bạt:** nếu một khách hay truy vấn `extra_fields['LogonProcessName']`,
thêm nó thành cột thật bằng `ALTER TABLE ... ADD COLUMN` rồi khai báo trong
`schema.py`. Cấu trúc lớn dần theo nhu cầu thật, không theo phỏng đoán ban đầu.

Cách kể trong báo cáo: *bộ cột chung là một **giao ước tối thiểu** — chỉ gồm
những khái niệm mà mọi nguồn log an ninh đều có (ai, làm gì, trên máy nào, từ
đâu, thành công hay thất bại). Phần riêng của từng nguồn được giữ nguyên ở tầng
mở rộng và đề bạt lên khi chứng minh được nhu cầu.*

### Một phân biệt bắt buộc: `host_name` khác `observer_host`

| Cột | Nghĩa | Ví dụ |
|---|---|---|
| `host_name` | máy mà sự kiện **xảy ra trên** | `mail-01` |
| `observer_host` | thiết bị **ghi lại** sự kiện | `fw-edge-01` |

Tường lửa ghi lại kết nối giữa `PC-042` và `8.8.8.8`: `host_name` rỗng (tường
lửa không biết tên máy), `observer_host = fw-edge-01`.

**Nếu gộp hai khái niệm này** thì log tường lửa đổ `fw-edge-01` vào `host_name`,
và câu hỏi *"máy nào bị dò mật khẩu nhiều nhất?"* trả lời là **tường lửa** — sai
hoàn toàn. Đây là lỗi kinh điển khi chuẩn hoá log; chuẩn ECS tách riêng `host.*`
với `observer.*` chính vì lý do này.

---

## 12. Cách chạy

```bash
# Nạp bằng dòng lệnh — toàn bộ 4 nguồn demo
uv run python -m app.data.load --all

# Một nguồn
uv run python -m app.data.load --source sshd_auth

# Chạy thử, không ghi gì
uv run python -m app.data.load --source sshd_auth --dry-run

# Nạp mẫu quy tắc dựng sẵn (một lần; chạy lại để cập nhật)
uv run python -m app.data.seed_templates

# CSDL tạo trước B12: đổi cột IP sang IPv6, dựng lại bảng gold (chạy lại vô hại)
uv run python scripts/migrate_b12.py

# Đo độ đúng ECS so với Elastic (tải log test của Elastic về datasets/raw/_vendor/, không commit)
bash scripts/fetch_vendor_samples.sh
uv run python scripts/ecs_accuracy.py              # tất cả mẫu
uv run python scripts/ecs_accuracy.py sysmon       # một mẫu, kèm từng trường

# Kiểm chứng
uv run python scripts/verify_clickhouse.py    # 30/30
uv run python scripts/verify_postgres.py      #   8/8
uv run pytest tests/test_mapping.py tests/test_ingest_api.py tests/test_ingest_v2.py \
  tests/test_templates.py tests/test_templates_b13.py tests/test_infer.py tests/test_ui_b11.py \
  tests/test_ecs.py tests/test_health.py tests/test_b12.py -q
```

Qua web: `http://localhost:3000` → **Nạp dữ liệu**.

---

## 13. Trạng thái

| Phần | Mức |
|---|---|
| Bộ máy ánh xạ YAML, 8 phép biến đổi | ✅ chạy thật |
| Nạp bằng dòng lệnh | ✅ 584 sự kiện, 4 nguồn |
| Tải file lên qua web, ba bước | ✅ chạy thật |
| Nối CSDL có sẵn (PostgreSQL, ClickHouse) | ✅ chạy thật |
| AI gợi ý ánh xạ | ✅ chạy thật |
| Thư viện mẫu dùng lại | ✅ 15 mẫu dựng sẵn (+ 4 nguồn demo), tự chọn theo điểm khớp |
| Log chưa có mẫu: suy ra regex, AI đề xuất có kiểm | ✅ `mapping/infer.py` (plan v2 mục 9) |
| Giao diện `derive` / multiline / `fallback` / ghép trường | ✅ (plan v2 mục 10) |
| Truy vấn bằng tên ECS (`soc.ecs_events`) | ✅ (plan v2 mục 9) |
| Nhật ký nạp + chất lượng | ✅ ghi vào PostgreSQL |
| Đo độ phủ M1…M4 (`coverage.py`) | ✅ so với Elastic, 15 mẫu · 1.341 bản ghi: bóc 99,5% · phủ 96,8% · đúng 97,2% |
| Sức khoẻ nguồn log (tỉ lệ bóc tụt, cột rỗng dần, agent sống mà hết sự kiện) | ✅ `app/data/health.py`, dashboard + trang nạp (plan v2 mục 12) |
| v2: JSON lồng sâu, IPv6, strptime + múi giờ, `derive`, RFC 5424 / kv_line / multiline | ✅ `tests/test_ingest_v2.py` |
| Đọc `.evtx` trực tiếp | ✅ `python-evtx`; kiểm trên 6 file .evtx tấn công thật (plan v2 mục 7) |
| Cột IP kiểu IPv6; cột `user_target_name`, `dns_question_name`, `tls_server_name`, `registry_path`, `cloud_account_id`, `cloud_region` | ✅ B12 (plan v2 mục 13); nâng CSDL đang chạy: `scripts/migrate_b12.py` |

Bằng chứng cho tính tổng quát: **pfSense và Suricata được ánh xạ tay với tỉ lệ
11/14 và 16/18 trường, không sửa một dòng Python nào.** Lưu ý: trước v2, các
trường lồng nhau của Suricata thực tế ra rỗng lúc nạp (bẫy 4) — con số này cần đo lại.
Thử thật qua giao diện (23/11/2026): file CEF tường lửa 12 dòng → bóc 12/12, nạp vào nguồn
`firewall_cef`, gợi ý câu hỏi trên nguồn mới hiện ngay.

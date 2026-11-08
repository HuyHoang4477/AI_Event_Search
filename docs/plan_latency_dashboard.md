# Kế hoạch: giảm độ trễ điều tra · trang Tổng quan · tối ưu Dashboard

> Cập nhật 04/11/2026. Kế hoạch chi tiết (có lệnh chạy thử, thứ tự làm) nằm ở
> `PLAN.md` ở thư mục gốc (không đưa lên GitHub).
>
> Ba đầu việc: **4** tối ưu độ trễ điều tra · **6** trang Tổng quan ·
> **7** tối ưu Dashboard. Mục 6 và 7 cùng chạm `/dashboard` nên làm liền nhau
> (6 = làm gì hiển thị, 7 = làm cho nhanh).

---

## Hiện trạng (đọc từ code, chưa đo)

Chưa có số đo độ trễ thật. Việc đầu tiên là có số (xem "Bước 0"); các nghi vấn
dưới đây là **giả thuyết cần đo**, không phải kết luận.

### Điều tra (`POST /api/chat` → duyệt → chạy → phân tích)

| # | Quan sát | Chỗ trong code |
|---|---|---|
| 1 | `/api/chat` chạy **đồng bộ** toàn bộ bước lập kế hoạch trong request (timeout phía FE 120 s). Trong khi đó `approve` đã chạy nền + hỏi lại. | `app/api/routes_chat.py:111` |
| 2 | Vòng công cụ tốn 1 lượt LLM cho mỗi công cụ tra danh mục (`list_columns`, `describe_column`, …), dù danh mục cột **đã nằm sẵn trong system prompt**. Tối đa 5 lượt + 1 lượt ép kết thúc, nhân với tối đa 3 lần sửa phiếu ⇒ **tới ~18 lượt gọi LLM** ở trường hợp xấu nhất. | `app/tools/loop.py`, `app/agents/data_agent.py:127` |
| 3 | Sau khi duyệt, `execute → chart → security` chạy nối tiếp; người dùng chỉ thấy biểu đồ khi cả Security Agent (tới 8 lượt công cụ) chưa xong? Cần kiểm xem FE có hiện kết quả ở trạng thái `analyzing` không. | `app/agents/graph.py:159-285` |
| 4 | 3 phép kiểm tra MITRE (`run_all`) chạy **tuần tự**, và chỉ bắt đầu sau khi truy vấn chính xong dù chúng chỉ phụ thuộc cửa sổ thời gian. | `app/detect/probes.py:182` |
| 5 | `data_max_timestamp()` = `SELECT max(timestamp)` trên cả bảng, gọi ở **mỗi** `/chat` và `/approve` (và 5 lần mỗi lần mở dashboard). Bảng có `ORDER BY (event_category, timestamp, event_id)` nên `max(timestamp)` không dùng được khoá sắp xếp. | `app/query/executor.py:135`, `database/clickhouse/01_schema.sql:92` |
| 6 | `build_system_prompt` đọc file prompt + dựng danh mục 4 bảng ở **mỗi lượt plan**; `build_provider` dựng client mới mỗi request. | `app/agents/data_agent.py:59`, `app/api/deps.py:47` |
| 7 | **Lỗi thật** (không phải tối ưu): trong `node_security`, nhánh `except` dùng `r.llm_calls` khi `r` chưa được gán ⇒ `UnboundLocalError` che mất lỗi gốc của Security Agent. | `app/agents/graph.py:246-253` |
| 8 | `lru_cache` giữ **một** `clickhouse_connect` client dùng chung cho mọi luồng. Các route `def` chạy trong threadpool nên dashboard (6 request song song) có thể đụng lỗi "concurrent queries within the same session". Cần kiểm chứng. | `app/query/executor.py:40` |

### Dashboard / Tổng quan (`frontend/src/app/dashboard/page.jsx`)

| # | Quan sát |
|---|---|
| 1 | Mở trang = **6 request**, mỗi cái gọi `max(timestamp)` rồi mới chạy truy vấn thật ⇒ ~12 truy vấn ClickHouse; `distribution` bị gọi 2 lần (loại, kết quả). |
| 2 | Mọi thẻ quét thẳng `soc_unified_events` (kể cả cửa sổ 30 ngày) với 5 phép `uniq`. Bảng đếm sẵn `gold_*_1m` chỉ phủ xác thực/quét/phiên nên chưa dùng được cho thẻ tổng. |
| 3 | `recent` = `ORDER BY timestamp DESC LIMIT n` trên bảng khoá `event_category` đầu ⇒ sắp xếp lại gần như cả tenant. |
| 4 | Không cache phía máy chủ; phía FE `staleTime` 15 s, chưa có `placeholderData`/skeleton nên đổi khoảng 24h/7d/30d làm biểu đồ nhấp nháy. Một lỗi duy nhất làm hiện banner lỗi chung cho cả trang. |
| 5 | Nội dung trang còn nghèo cho SOC: chưa so sánh với kỳ trước, chưa có tín hiệu MITRE, thẻ chưa bấm đi tiếp được. |

---

## Bước 0 — Có số đo và có dữ liệu để đo (làm trước, ~0,5 ngày)

Không tối ưu khi chưa đo. Hai việc:

1. **Bộ dữ liệu thử** — xem `PLAN.md` mục A. Tóm tắt:
   - Dữ liệu demo **đã có** trong ClickHouse đang chạy: 584 sự kiện
     (acme: apache 437, sshd 133, pfsense 6; globex: winsec 8), ngày 07/03/2026.
     Đủ để thử "chạy được không", **quá nhỏ để thấy độ trễ**.
   - Thêm `scripts/gen_bench_data.py`: sinh 1–5 triệu sự kiện tổng hợp bằng
     `INSERT … SELECT … FROM numbers()` vào một `source_system` riêng
     (`bench_synth`) để xoá sạch bằng `DROP PARTITION`.
2. **Script đo** `scripts/bench_investigation.py` và `scripts/bench_dashboard.py`:
   in bảng p50/p95 theo từng bước (`plan`, từng lượt LLM, từng công cụ,
   `execute`, `security`). Log `investigation.node … duration_ms` đã có sẵn nên
   chỉ cần thêm `timings` vào `RunState.public()` để FE/ script đọc.

Ghi số "trước" vào bảng ở cuối file này.

---

## Việc 4 — Tối ưu độ trễ điều tra

Sắp xếp theo lợi/công, làm từ trên xuống; **mỗi mục đo lại** rồi mới sang mục sau.

| Mức | Việc | Kỳ vọng | Rủi ro |
|---|---|---|---|
| 🔴 | **Sửa lỗi `r` chưa gán** ở `node_security` (mục 7 bảng trên) + test | đúng lỗi, không tốn công | không |
| 🔴 | **Cache "bây giờ"**: `data_max_timestamp` cache TTL 30–60 s theo tenant (và dùng chung với dashboard). Khi nạp dữ liệu mới thì xoá cache | −1 truy vấn quét bảng mỗi request | số liệu cũ ≤ TTL; chấp nhận được vì "bây giờ" neo theo log lịch sử |
| 🔴 | **Bớt lượt LLM của công cụ tra danh mục**: danh mục cột đã nằm trong prompt, nên gỡ `list_columns`/`describe_column` khỏi vòng plan (hoặc trả về ngay từ prompt) và hạ `data_agent_max_tool_calls` 5 → 3 | −1…3 lượt LLM mỗi câu hỏi | tăng nhẹ tỉ lệ phiếu sai ⇒ **đo lại NL2SQL** (`eval/run_nl2sql_eval.py`) để chắc không tụt |
| 🔴 | **Hiện kết quả ngay sau `execute`**: biểu đồ + bảng hiện ở trạng thái `analyzing`, phần phân tích MITRE đổ vào sau | độ trễ *cảm nhận* giảm bằng cả thời gian Security Agent | cần FE hiển thị từng phần |
| 🟡 | **Chạy 3 phép kiểm tra MITRE song song** (ThreadPoolExecutor) và **khởi động sớm**: ngay khi biết cửa sổ thời gian (lúc đang chờ người duyệt) | −2/3 thời gian probe; phần còn lại được che bởi thời gian người nghĩ | cần client ClickHouse an toàn đa luồng (mục 8) |
| 🟡 | **`/api/chat` chạy nền + 202** giống `approve` | không bị treo request, FE không còn đợi 120 s | đổi hợp đồng API ⇒ sửa FE + test |
| 🟡 | **Cache theo `lru_cache`**: nội dung file prompt, `build_system_prompt` theo (tenant-agnostic) danh mục, `build_provider` theo (kind, model) | vài chục ms/request | thấp |
| 🟡 | **Giữ nguyên tiền tố prompt cố định** (system + danh mục đứng đầu, phần biến đổi đứng cuối) để tận dụng prompt cache của nhà cung cấp; kiểm bằng số token cache trong phản hồi | giảm TTFT ở các lượt sau | phụ thuộc nhà cung cấp |
| ⚪ | Cache phiếu theo `hash(prompt, tenant, nguồn, ngữ cảnh)` cho câu hỏi lặp lại | câu lặp ~0 LLM | phải vô hiệu khi đổi dữ liệu/ngữ cảnh; chỉ làm nếu đo thấy câu lặp nhiều |
| ⚪ | Streaming (SSE) thay hỏi lại mỗi giây | cảm giác mượt, không giảm tổng thời gian | công sức vừa |
| ⚪ | Thử mô hình nhanh hơn cho Security Agent qua `SECURITY_LLM_MODEL` | tuỳ mô hình | phải đo lại chất lượng MITRE |

**Mục tiêu đề xuất** (chỉnh sau khi có số "trước"): thời gian từ lúc gửi câu hỏi
đến lúc hiện phiếu chờ duyệt, và từ lúc duyệt đến lúc có biểu đồ — mỗi đoạn
giảm ≥ 40 % ở p50; tổng số lượt LLM trung bình mỗi câu hỏi giảm ≥ 1.

**Không đánh đổi:** không nới guardrail, không đưa `run_sql` hay dòng thô vào
vòng LLM để đi tắt. Các test `test_guardrail.py`, `test_tools.py`,
`test_graph.py` phải vẫn xanh.

---

## Việc 6 — Trang Tổng quan (`/dashboard`)

Làm sau khi có endpoint gộp ở việc 7. Các hạng mục đề xuất, **cần bạn chốt phạm
vi** (xem "Câu hỏi mở"):

- 🔴 Thẻ có **so sánh kỳ trước** (▲/▼ %) cho tổng sự kiện, đăng nhập thất bại.
- 🔴 Mỗi thẻ/biểu đồ có **trạng thái riêng** (đang tải / rỗng / lỗi) thay vì
  một banner lỗi chung; trạng thái rỗng dẫn tới `/ingest` khi tenant chưa có nguồn.
- 🔴 **Bấm để điều tra**: bấm IP/tài khoản trong "Xuất hiện nhiều nhất" mở
  `/search` với câu hỏi dựng sẵn (người dùng vẫn phải duyệt như thường).
- 🟡 Khối **Tín hiệu MITRE**: chạy 3 phép kiểm tra (đã có, SQL viết sẵn) cho
  khoảng đang xem, hiện kỹ thuật nào kích hoạt kèm IP/máy. Dùng dữ liệu tổng hợp
  nên không phá nguyên tắc "AI không thấy log thô"; không gọi LLM.
- 🟡 Khối **sức khoẻ nguồn log** (`collectors.last_event_at`, đã có trong checklist đợt 5).
- 🟡 Tự làm mới 30–60 s, nút làm mới tay, hiển thị "cập nhật lúc …".
- ⚪ Xuất CSV từ từng bảng.

---

## Việc 7 — Tối ưu Dashboard

| Mức | Việc | Ghi chú |
|---|---|---|
| 🔴 | **Endpoint gộp** `GET /api/dashboard/overview?hours=` trả summary + timeline + 2 phân bố + top + recent trong một lần, tính "bây giờ" **một lần**. Giữ 5 endpoint cũ (để test và tương thích). | 6 request → 1; 12 truy vấn → ≤ 6 |
| 🔴 | **Cache máy chủ** TTL 15–30 s theo `(tenant, hours, field)`; vô hiệu khi có đợt nạp mới | số "neo theo sự kiện mới nhất" nên cache an toàn |
| 🔴 | **Chạy các truy vấn con song song** trong endpoint gộp, và **sửa client ClickHouse dùng chung** (`autogenerate_session_id=False` hoặc client theo luồng) | kiểm chứng mục 8 ở bảng hiện trạng trước |
| 🔴 | **`recent` và `max(timestamp)` không quét cả bảng**: lấy `max(timestamp)` từ bảng đếm sẵn/`system.parts` hoặc thêm một cột min/max theo phân vùng; `recent` giới hạn trong ngày của "bây giờ" (`WHERE timestamp >= now_anchor - 1 day`) để cắt phân vùng/granule | không đổi khoá sắp xếp của bảng chính |
| 🟡 | **Bảng đếm sẵn cho dashboard** `gold_dash_5m` (bucket 5 phút × tenant × source_system × event_category × event_outcome, đếm + `uniqState` IP/user/host) qua MATERIALIZED VIEW; thẻ tổng/timeline/phân bố đọc từ đây | **bẫy cũ:** MV chỉ bắt dữ liệu *mới*, phải chạy bù `INSERT … SELECT` (xem ghi chú đầu `04_gold.sql`) và thêm vào `05_grants.sql` + row policy theo tenant, nếu không sẽ **rò dữ liệu giữa khách hàng** |
| 🟡 | **FE**: một `useQuery` cho `overview`, `placeholderData: keepPreviousData`, skeleton, `refetchOnWindowFocus: false`, lazy-load Recharts bằng `next/dynamic` | giảm nhấp nháy và JS ban đầu |
| 🟡 | Giảm điểm vẽ: timeline 30 ngày dùng bucket `1d`, 7 ngày `1h`, 24h `15m`; giới hạn số điểm ≤ ~200 | nhẹ cho Recharts |
| ⚪ | Nén phản hồi (GZip middleware) nếu payload > vài chục KB | |

**Kiểm tra:** thêm test cho endpoint gộp (cùng số liệu với 5 endpoint cũ trên
dữ liệu demo), test cách ly tenant cho bảng đếm mới (acme không thấy globex),
và `scripts/bench_dashboard.py` so p50/p95 trước/sau trên 1 triệu dòng.

---

## Thứ tự làm đề xuất

1. Bước 0: dữ liệu thử + script đo + số "trước".
2. Sửa lỗi `node_security`, cache "bây giờ", kiểm chứng lỗi client ClickHouse đa luồng.
3. Việc 7 (endpoint gộp + cache + song song) — nhanh thấy kết quả, mở đường cho việc 6.
4. Việc 4 (bớt lượt LLM → hiện kết quả sớm → probe song song).
5. Việc 6 (nội dung Tổng quan).
6. Việc 7 phần nặng (bảng đếm `gold_dash_5m`) nếu số đo cho thấy cần.
7. Chạy lại eval (NL2SQL, redteam, MITRE) + `uv run pytest -q`; ghi số "sau".

## Câu hỏi mở

1. "Tổng quan" (6) có đúng là trang `/dashboard` không, hay là trang chủ `/`
   (chọn Nạp dữ liệu / Điều tra)? Kế hoạch này giả định là `/dashboard`.
2. Mục tiêu độ trễ cụ thể (giây) để bảo vệ là bao nhiêu?
3. Có chấp nhận hạ số lượt công cụ của Data Agent (5 → 3) nếu NL2SQL không tụt quá ~2 điểm %?

## Số đo "trước" (04/11/2026, WSL2, gemini-3.5-flash-lite, ClickHouse 2 triệu dòng bench)

Đo bằng `scripts/bench_investigation.py`, `scripts/bench_dashboard.py`; dữ liệu
sinh bằng `scripts/gen_bench_data.py`.

| Chỉ số | Trước |
|---|---|
| Gửi câu hỏi → phiếu chờ duyệt (p50 / p95) | 13,0 s / 17,9 s |
| Duyệt → xong hết (p50 / p95) | 6,1 s / 7,0 s (gần như toàn là Security Agent; `execute` 25 ms) |
| Số lượt LLM trung bình / câu hỏi | 6,5 |
| Tỉ lệ thời gian nằm ở LLM | 98 % |
| Dashboard tuần tự, cửa sổ 24h / 30 ngày | 118 ms / 205 ms (6 lời gọi) |
| Dashboard: truy vấn ClickHouse / lần mở | ≈ 11 |
| Dashboard: 6 request song song | **lỗi** "concurrent queries within the same session" (25/30 lời gọi) |

### Điều đo được thay đổi thứ tự ưu tiên

1. **Thời gian đang nằm ở LLM, không ở ClickHouse.** ClickHouse trả lời trong
   vài chục ms kể cả với 2 triệu dòng. Tối ưu truy vấn/gold cho dashboard
   **chưa cần** — đừng làm `gold_dash_5m` (việc 7, mức 🟡) khi chưa có lý do.
2. **~9 s của mỗi lượt lập kế hoạch là chi phí mở kết nối mới tới Google, không
   phải suy luận.** Lượt LLM đầu tiên của mỗi `build_provider()` mất 8,7–9,9 s,
   các lượt sau của cùng provider chỉ ~1,0–1,6 s (cả với prompt đầy đủ 10 nghìn
   ký tự). `socket.getaddrinfo("generativelanguage.googleapis.com")` mất
   **7,5 s** trên máy này (IPv4 nối 43 ms; IPv6 hỏng ngay) — tức DNS/AAAA chậm
   của WSL. `graph_context()` dựng provider mới **mỗi request** nên mỗi câu hỏi
   trả ~8 s đó; provider cũ để nguội cũng trả lại ~8 s.
   → Sửa: tái dùng provider/HTTP client (kèm keep-alive), làm nóng kết nối lúc
   khởi động, và sửa DNS cho WSL (tắt AAAA/`options single-request`, hoặc ghim
   IPv4). Dự kiến −8 s mỗi lượt plan, gần như miễn phí.
3. Key Gemini cũ (trong `.env`) **chậm bất thường**: 11–33 s cho một câu "xin
   chào" (key mới ~1 s). Nên coi là hạn mức/throttle của key đó; kiểm tra lại
   hạn mức hoặc đổi key.
4. Sau khi bỏ chi phí kết nối, plan còn ~3–9 s và Security Agent ~5–6 s; hai
   khoản này mới là chỗ giảm số lượt LLM (3 lượt Security Agent, 2–6 lượt công
   cụ plan) có ý nghĩa.
5. Lỗi dùng chung client ClickHouse giữa các luồng là **có thật** và là lỗi
   chức năng (HTTP 400 khi trình duyệt tải dashboard 6 request cùng lúc), không
   chỉ là hiệu năng. Sửa trước tiên.

> Chưa đo: tải thật qua HTTP (cần đăng nhập), 10 triệu dòng trở lên.

## Số đo "sau" vòng sửa 1 (04/11/2026)

Đã làm: tái dùng LLM provider + keep-alive 120 s + bộ đệm DNS + làm nóng lúc
khởi động; tắt session_id dùng chung của client ClickHouse; sửa lỗi `r` chưa
gán ở `node_security`; đệm "bây giờ" 30 s; `GET /api/dashboard/overview`
(song song, đệm 20 s, lỗi cô lập từng khối) và trang Tổng quan dùng đúng 1
request.

| Chỉ số | Trước | Sau |
|---|---|---|
| Gửi câu hỏi → phiếu chờ duyệt (p50 / p95) | 13,0 s / 17,9 s | 5,3 s / 11,8 s (p95 là lượt đầu tiên của tiến trình, ~7 s DNS nguội; server đã làm nóng lúc khởi động) |
| Duyệt → xong (p50) | 6,1 s | 6,7 s (không đổi — chưa đụng Security Agent) |
| Dashboard song song 6 request | 25/30 lỗi HTTP 400 | 0 lỗi |
| Dashboard: truy vấn ClickHouse / lần mở | ≈ 11 | 7 (và 0 khi trúng đệm 20 s) |
| Dashboard: request / lần mở | 6 | 1 |

Còn lại cho việc 4: 3 lượt LLM của Security Agent (~6 s) và 2–6 lượt công cụ
của Data Agent (mỗi lượt ~1,2–1,5 s) — đây là chỗ sau này giảm số lượt LLM.
Gốc của DNS chậm là bộ phân giải của WSL (`/etc/resolv.conf` → 172.31.176.1,
~7,5 s mỗi lần tra); đổi `nameserver` là sửa tận gốc, ngoài phạm vi repo.

## Vòng sửa 2 — giảm lượt LLM của Data Agent (04/11/2026)

Nguyên nhân tìm được: tác tử gọi `preview_query` 3–5 lần mỗi câu hỏi, phần lớn
vì ClickHouse báo `ILLEGAL_AGGREGATION` — mô hình viết `filters: failures > 0`
kèm `sum(failures) AS failures`. Đây cũng chính là lỗi ngữ nghĩa WHERE/HAVING đã
ghi trong checklist đợt 4 (ra 30 thay vì 87).

Đã làm:
- `app/query/compiler.py`: bộ lọc `gt/gte/lt/lte/eq` trên **cột số đo đã được
  cộng dồn** tự chuyển thành `HAVING` (có ghi chú trong `notes`). Test:
  `tests/test_compiler_having.py`.
- `app/agents/data_agent.py`: sau lớp 3, hệ thống **tự chạy thử** (`SELECT count()`);
  lỗi ClickHouse quay lại thành lượt sửa. Tác tử không cần tự gọi `preview_query`.
- `prompts/data_agent.system.md`: nộp thẳng `submit_query`; điều kiện trên tổng
  theo nhóm dùng `having`.

| Chỉ số (dữ liệu demo sạch, đã dọn bench) | Gốc | Sau vòng 1 | Sau vòng 2 |
|---|---|---|---|
| Gửi câu hỏi → chờ duyệt, p50 | 13,0 s | 5,3 s | **2,6 s** |
| Số lượt LLM / câu hỏi (cả plan + security) | 6,5 | 6,7 | 5,5 |
| NL2SQL: phiếu sinh được SQL hợp lệ | 54/60 | — | 59/60 |
| NL2SQL: đúng kết quả | 17/60 (28,3 %) | — | 27/60 (45,0 %) |
| NL2SQL: lượt LLM trung bình / câu | 2,5 | — | 1,9 |

Lưu ý khi đọc bảng NL2SQL: cột "Gốc" là `eval/results/nl2sql_main.json` đã có sẵn
(chạy trước đó, chưa rõ cùng mô hình/cấu hình) nên **không phải so sánh có kiểm
soát**; chỉ kết luận được là không tụt, không kết luận được mức tăng là do sửa
bộ dịch hay do mô hình. Kết quả mới ở `eval/results/nl2sql_after_opt.json`.

Chưa đổi: Security Agent vẫn 3 lượt LLM (~7 s) — đây là phần suy luận MITRE có
giá trị, giảm nó cần cân nhắc chất lượng. FE đã hiện bảng/biểu đồ ngay khi
`execute` xong (đọc `run.result` bất kể trạng thái), nên người dùng thấy kết
quả ~1 s sau khi duyệt, phần phân tích đến sau.

## Việc 6 — Trang Tổng quan (04/11/2026)

Đã làm (`/dashboard`, `GET /api/dashboard/overview`):
- Thẻ có ▲/▼ so với **kỳ trước cùng độ dài** (đăng nhập thất bại tăng = màu đỏ).
  Dữ liệu demo chỉ có 1 ngày nên hiện "chưa có số liệu kỳ trước".
- Khối **Tín hiệu MITRE ATT&CK**: chạy 3 phép kiểm tra SQL viết sẵn (T1046,
  T1110, T1078), không dùng LLM; mỗi dòng có liên kết "điều tra".
- **Bấm để điều tra**: IP/tài khoản/máy trong "Xuất hiện nhiều nhất" và dòng tín
  hiệu mở `/search?q=…`. Chỉ điền sẵn ô hỏi, không tự gửi — vẫn qua bước duyệt.
- Trạng thái riêng từng khối (lỗi một khối không làm hỏng cả trang); trạng thái
  rỗng dẫn tới `/ingest`; khối **Nguồn log** (số sự kiện, sự kiện mới nhất).
- Tự làm mới 60 s, nút "Làm mới", hiện giờ cập nhật.

Chưa làm: xuất CSV (⚪). Chưa kiểm bằng trình duyệt thật (cần đăng nhập): mới
kiểm `next build` thành công và backend trả đúng trên dữ liệu demo (cả 3 kỹ
thuật kích hoạt trên IP 203.0.113.45).

## Rà soát lần cuối (04/11/2026) — đã sửa

- **Bộ đệm DNS** (`app/llm/netcache.py`) chỉ đệm host đã đăng ký (nhà cung cấp
  LLM). Bản đầu đệm mọi tên máy ngoài ⇒ trong docker, `clickhouse`/`postgres` có
  thể giữ IP cũ tới 15 phút sau khi tạo lại container.
- **Bộ dịch `HAVING`** chỉ áp cho bảng đếm sẵn (`v_*_1m`) hoặc khi bí danh trùng
  tên cột. Bản đầu áp cả bảng sự kiện thô, nơi lọc từng dòng theo số đo là hợp
  lệ ⇒ có thể đổi nghĩa truy vấn. Có test cho cả hai trường hợp.
- **Chạy thử tự động** dùng `EXPLAIN PLAN` (bắt được `ILLEGAL_AGGREGATION`,
  không thực thi) thay vì chạy lại cả truy vấn.
- Đã kiểm: không có khoá API nào lọt vào file; dữ liệu bench đã dọn sạch cả bảng
  chính lẫn 3 bảng gold; mọi đường nạp (web, CSDL ngoài, collector, dòng lệnh)
  đều qua `pipeline.ingest` nên đều xoá đệm "bây giờ".

### Còn lại, có chủ đích chưa làm
- Security Agent vẫn 3–4 lượt LLM (~6,5 s) — giảm sẽ ảnh hưởng chất lượng MITRE.
- `/api/chat` vẫn đồng bộ (nay ~2 s nên ít cấp bách); xuất CSV; SSE.
- `@app.on_event("startup")` đã bị FastAPI đánh dấu cũ (chỉ cảnh báo); đổi sang
  `lifespan` khi tiện.
- Cấu hình CORS của module đăng nhập chỉ cho `AUTH_FRONTEND_URL` (compose đặt
  `localhost:5173`) nên chạy frontend ở cổng 3000 sẽ bị chặn — việc của nhóm auth.
- 4 test hỏng có sẵn (đều liên quan đăng nhập/phạm vi kỹ thuật), không do các
  thay đổi này.

## Vòng 3 — cache dashboard: sửa sót + hiển thị tức thì khi tải lại trang (08/11/2026)

Vấn đề: (1) sau khi nạp dữ liệu, trang tổng quan có thể cũ tới 20 s vì nạp chỉ xoá
cache "bây giờ" mà không xoá cache `overview`; (2) F5 làm trống trang một nhịp vì
react-query chỉ giữ cache trong bộ nhớ.

| # | Việc | Cách làm |
|---|---|---|
| 1 | Xoá cache `overview` sau mỗi lần nạp | `executor.on_data_changed(hook)`: `invalidate_now_cache` (đã được mọi đường nạp gọi) chạy thêm các hook; dashboard đăng ký hook xoá `_ov_cache` của tenant |
| 2 | F5 thấy số liệu ngay | FE lưu bản `overview` gần nhất vào `localStorage` (khoá theo tenant + user + khoảng giờ + trường top), dùng làm `placeholderData`, rồi cập nhật ngầm; ghi chú "bản lưu, đang cập nhật…" |
| 3 | Không rò dữ liệu giữa người dùng | khoá có tenant + user id; chỉ đọc sau khi biết người dùng; **không lưu `recent`** (có dòng log thô); xoá hết khi đăng xuất hoặc gặp 401; bản lưu quá 24 giờ bị bỏ |
| 4 | Redis | KHÔNG làm: một worker, truy vấn < 0,4 s; chỉ đáng khi chạy nhiều worker/máy |

Kiểm: test backend cho (1); `next build` trong bản sao ở thư mục tạm (vì `frontend/.next` thuộc root).

### Kết quả vòng 3 (08/11/2026)
- Backend: `executor.on_data_changed` + `routes_dashboard._clear_overview`; nạp dữ liệu xoá đệm `overview` của ĐÚNG tenant (test `test_nap_du_lieu_xoa_cache_tong_quan_cua_dung_khach_hang`).
- Frontend: `src/lib/dash-cache.js` (lưu/đọc/xoá, khoá theo tenant+user+giờ+trường, không lưu `recent`, hạn 24 giờ), dùng làm `placeholderData` ở trang Tổng quan; xoá khi đăng xuất (3 nơi ở trang login) và khi gặp 401.
- Kiểm: `next build` trong bản sao thư mục tạm — 11 trang đạt (gồm /ingest, /search → trả nợ build); script node kiểm dash-cache 6/6; pytest 233 đạt + 4 hỏng có sẵn.
- Chưa kiểm bằng trình duyệt thật (cần bạn bấm F5 trên /dashboard xem có hiện ngay và dòng "(bản lưu, đang cập nhật…)").

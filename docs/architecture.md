# Kiến trúc — từng thành phần, từng file, từng vai trò

> Tài liệu tra cứu. Đọc để biết **code nằm ở đâu và vì sao ở đó**.
>
> Muốn hiểu hệ thống *làm gì* thì đọc [ai_module.md](ai_module.md) trước.
> Muốn biết *còn phải làm gì* thì đọc [checklist.md](checklist.md).
>
> Cập nhật: 20/09/2026 · 233 test đạt · 43 điểm cuối API

---

## 1. Nhìn từ trên xuống

Hệ thống có **bốn tầng**, và ranh giới giữa chúng là ranh giới an toàn chứ
không phải ranh giới thư mục cho gọn:

```
┌──────────────────────────────────────────────────────────────┐
│ GIAO DIỆN          frontend/                                 │
│ Next.js · 6 trang · nói chuyện với backend qua HTTP          │
└───────────────────────────┬──────────────────────────────────┘
                            │ JSON
┌───────────────────────────▼──────────────────────────────────┐
│ API                app/api/          43 điểm cuối            │
│ Nơi DUY NHẤT biết tới HTTP. Lấy tenant từ token, không bao    │
│ giờ từ thân yêu cầu.                                          │
└───────────────────────────┬──────────────────────────────────┘
                            │
        ┌───────────────────┼───────────────────┐
        │                   │                   │
┌───────▼──────┐  ┌─────────▼────────┐  ┌───────▼───────────┐
│ TÁC TỬ       │  │ TRUY VẤN         │  │ DỮ LIỆU           │
│ app/agents/  │  │ app/query/       │  │ app/data/         │
│ app/tools/   │  │ phiếu → SQL →    │  │ YAML → ánh xạ →   │
│ app/llm/     │  │ 4 lớp kiểm duyệt │  │ ClickHouse        │
│ app/rag/     │  │                  │  │                   │
│ app/detect/  │  │                  │  │                   │
└───────┬──────┘  └─────────┬────────┘  └───────┬───────────┘
        └───────────────────┼───────────────────┘
                            │
┌───────────────────────────▼──────────────────────────────────┐
│ LƯU TRỮ                                                       │
│ ClickHouse  log + bảng đếm sẵn   │  PostgreSQL  vận hành      │
│ (hàng trăm triệu dòng, chỉ ghi   │  (vài nghìn dòng, sửa      │
│  thêm, quét khối lớn)            │   liên tục, có giao dịch)  │
└──────────────────────────────────────────────────────────────┘
```

**Quy tắc phụ thuộc:** tầng dưới không bao giờ import tầng trên. `app/query/`
không biết HTTP tồn tại; `app/data/` không biết tác tử tồn tại. Nhờ vậy đổi
giao diện hay đổi nhà cung cấp AI không đụng tới phần chịu lực.

---

## 2. `app/llm/` — lớp trừu tượng mô hình ngôn ngữ

*"Thay được bất kỳ AI nào"* của đề tài nằm ở đây, và chỉ ở đây.

| File | Dòng | Vai trò |
|---|---|---|
| `base.py` | 293 | Giao diện `LLMProvider` (3 hàm) + vòng lặp sửa lỗi dùng chung + bóc JSON khỏi code fence |
| `openai_compat.py` | 244 | Một lớp phủ OpenAI, DeepSeek, Gemini, Groq, Ollama, vLLM + lớp riêng cho Anthropic |
| `registry.py` | 103 | Nơi **duy nhất** biết tên nhà cung cấp cụ thể. Mọi chỗ khác chỉ thấy `LLMProvider` |
| `json_schema.py` | 143 | Dựng JSON Schema cho từng chế độ ép JSON + **trải phẳng `$ref`** |
| `fake.py` | 102 | Nhà cung cấp giả, trả lời theo kịch bản — để test tất định, không tốn tiền |

**Ba hàm, hết:** `complete()` sinh chữ · `structured()` ép JSON đúng mẫu ·
`call_with_tools()` gọi công cụ.

Đặt `structured()` trên giao diện chung là quyết định then chốt: nhà cung cấp
tự chọn *cách* ép JSON (`NATIVE_JSON_SCHEMA` / `TOOL_CALL` / `JSON_MODE` /
`PROMPT_AND_REPAIR`), còn code tác tử không có một dòng nào phụ thuộc.

> **`json_schema.py` từng làm hỏng hẳn tác tử an ninh.** Mẫu lồng nhau sinh
> ra `{"$ref": "#/$defs/X"}`, mà nhiều endpoint không tự giải `$ref` — mô
> hình chỉ thấy một con trỏ nên **đoán mò tên trường**. Sau khi trải phẳng:
> tác tử an ninh ra kết luận ngay lần đầu, và tác tử dữ liệu giảm từ 6 lượt
> gọi công cụ xuống 2.

---

## 3. `app/query/` — phiếu truy vấn, dịch SQL, kiểm duyệt

Tầng chịu lực của toàn bộ luận điểm an toàn.

| File | Dòng | Vai trò |
|---|---|---|
| `ir.py` | 247 | **Phiếu truy vấn**. Không có ô `select_fields`, không có `intent="search"` — về cấu trúc không có cách nào trả về một dòng log |
| `catalog.py` | 316 | Danh mục cột + **vai trò** (`dimension`/`identifier`/`measure`/`text`/`meta`). Vai trò quyết định cột được dùng thế nào |
| `compiler.py` | 334 | Phiếu → SQL bằng **cây cú pháp sqlglot**, không nối chuỗi. Tự chèn ràng buộc thời gian, `tenant_id`, bộ lọc nguồn |
| `guardrail.py` | 528 | Ba lớp kiểm duyệt: L1 phiếu (7 mục), L2 cây cú pháp (9 mục), L3 chứng minh chỉ-tổng-hợp (4 mục) |
| `executor.py` | 135 | Chạy SQL. Hai hàm tách bạch: `run_aggregate()` cho tác tử, `run_rows()` cho người |
| `results.py` | 145 | `to_llm_context()` — hàm **duy nhất** đưa được kết quả vào prompt, và nó chỉ nhận `AggregateResult` đã kiểm chứng |

**Vì sao tách `run_aggregate` và `run_rows`:** chúng dùng **hai tài khoản
ClickHouse khác nhau**. `soc_ai_<khách>` không được cấp quyền đọc `event_raw`;
`soc_explorer_<khách>` thì được. Ranh giới là quyền cơ sở dữ liệu, không phải
lời hứa trong code.

`results.py` là chốt ở tầng **kiểu dữ liệu**: `RowResult` không có đường nào
tới `to_llm_context()`. Chạy `grep -rn "to_llm_context" app/` ra một danh sách
ngắn — chính là bằng chứng.

---

## 4. `app/tools/` — công cụ của tác tử

**Danh sách công cụ CHÍNH LÀ hàng rào an toàn**, không phải tiện ích.

| File | Dòng | Vai trò |
|---|---|---|
| `base.py` | 163 | Khung công cụ + `assert_read_only()` — chặn `run_sql`, `read_file`, `http_get`… ngay từ registry |
| `loop.py` | 165 | Vòng lặp gọi công cụ. Lỗi tham số thành **một lượt sửa**, không phải ngoại lệ thoát ra |
| `data_tools.py` | 365 | 8 công cụ của tác tử dữ liệu |
| `security_tools.py` | 390 | 6 công cụ của tác tử an ninh |

**8 công cụ dữ liệu:** `list_columns`, `describe_column`, `get_distinct_values`,
`get_time_bounds`, `search_examples`, `preview_query`, `submit_query` ⏹,
`ask_clarification` ⏹.

`preview_query` đáng giá nhất: dịch phiếu ra SQL rồi **chỉ chạy `SELECT
count()`**. Ra 0 dòng → tác tử biết lọc sai. Nó biến tác tử từ "sinh rồi cầu
may" thành tác tử tự kiểm chứng, mà không lộ gì.

**6 công cụ an ninh:** `correlate_entity`, `check_baseline`, `run_probe`,
`search_attack_knowledge`, `get_technique_details`, `submit_assessment` ⏹.

`correlate_entity` là thứ dựng được chuỗi tấn công — một bảng cho thấy cả câu
chuyện ba giai đoạn. `check_baseline` là cơ chế **duy nhất** để tác tử kết
luận "bình thường"; một hệ thống chỉ biết kêu tấn công là vô dụng trong SOC
thật.

---

## 5. `app/agents/` — điều phối đa tác tử

| File | Dòng | Vai trò |
|---|---|---|
| `graph.py` | 357 | Máy trạng thái 6 bước + **chốt dừng chờ người duyệt** + `approve()` / `reject()` |
| `state.py` | 164 | `RunState` — toàn bộ trạng thái một lượt, chuyển JSON được nên lưu và khôi phục được |
| `store.py` | 260 | Lưu/đọc trạng thái vào PostgreSQL. Lưu sau **mỗi** bước |
| `data_agent.py` | 197 | Câu hỏi → vòng lặp công cụ → phiếu → L1 → SQL → L3 |
| `security_agent.py` | 211 | Phép kiểm tra → MITRE → vòng lặp công cụ → kết luận → **kiểm chứng bằng chứng** |
| `context.py` | 224 | Ngữ cảnh chat đa lượt + **bốn trần cứng** chống rò rỉ chậm |
| `assessment.py` | 72 | Hình dạng kết luận an ninh. Tách riêng vì cả tác tử lẫn công cụ đều cần |

**Luồng:**

```
plan ⟲ (≤5 lượt công cụ) → await_approval ⏸ → revalidate_edit
                                              → execute → chart → security ⟲
```

Lưu sau mỗi bước nên chốt chờ duyệt **sống qua việc khởi động lại server**, và
giao diện hỏi lại là có timeline "tác tử đang suy nghĩ" miễn phí.

> **`context.py` là chỗ dễ rò rỉ nhất trong cả hệ thống**, vì dữ liệu tích tụ
> DẦN qua nhiều lượt mà không ai để ý. Bốn trần cứng: 5 lượt · 3 dòng mỗi
> lượt · 20 thực thể mỗi loại · 8.000 byte tổng. Có test chạy 10 lượt rồi
> khẳng định ngữ cảnh không chứa `message` hay `raw_source`.

---

## 6. `app/data/` — nạp và chuẩn hoá dữ liệu

| File | Dòng | Vai trò |
|---|---|---|
| `schema.py` | 640 | **Một nơi khai báo 65 cột.** Sinh ra DDL ClickHouse, danh mục cho AI, bảng độ phủ. `ip_sql()`: đọc cột IP (IPv6) ra chữ |
| `ecs.py` | 234 | Một nơi khai báo `tên ECS ↔ cột nội bộ` (66 trường); sinh view `soc.ecs_events` |
| `mapping/spec.py` | 531 | Cấu trúc YAML quy tắc ánh xạ. Điều kiện là **đối tượng có cấu trúc**, không phải chuỗi `eval` |
| `mapping/engine.py` | 988 | Bộ máy áp quy tắc: bóc dòng, `derive`, `fallback`, ghép trường, 8 phép biến đổi, ép kiểu theo cột đích |
| `mapping/timeparse.py` | 208 | Đọc giờ: ISO, epoch tự đoán đơn vị, syslog không năm, strptime, múi giờ |
| `mapping/detect.py` | 741 | Tự dò định dạng + 210 gợi ý tên cột + soạn YAML nháp |
| `mapping/infer.py` | 286 | Log text chưa có mẫu: suy ra regex tất định từ chính các dòng |
| `mapping/templates.py` | 105 | Đọc 19 mẫu YAML, chấm điểm khớp trên mẫu log tải lên |
| `pipeline.py` | 391 | **Một đường nạp duy nhất** cho cả dòng lệnh, tải file, nối CSDL và collector |
| `upload.py` | 190 | Giải mã file tải lên (bảng mã, nén, `.evtx`) |
| `load.py` | 208 | Cửa vào dòng lệnh — chỉ đọc file và in tiến độ, ghi thì gọi `pipeline.ingest()` |
| `registry.py` | 229 | Ghi nhật ký mỗi lần nạp vào PostgreSQL |
| `quality.py` | 126 | Phép kiểm chất lượng, đọc từ mục `quality` của YAML |
| `health.py` | 279 | Sức khoẻ nguồn: tỉ lệ bóc tụt, cột rỗng dần, agent sống mà hết sự kiện |
| `coverage.py` | 276 | Đo M1…M4: so đầu ra của mẫu với đầu ra ECS của Elastic |
| `migrate.py` | 213 | Chạy các file SQL ClickHouse theo thứ tự |
| `seed_templates.py` | 213 | Nạp 19 mẫu quy tắc dựng sẵn vào thư viện |

**`schema.py` là file đòn bẩy cao nhất.** Khai báo bộ cột một lần rồi *sinh
ra* mọi thứ khác — nó loại bỏ đúng nguyên nhân đã tạo ra tình trạng ba schema
mâu thuẫn trong repo ban đầu.

**`pipeline.py` sinh ra để không có hai đường code.** Trước đây chỉ có đường
dòng lệnh; thêm đường web mà viết lại logic nạp là tạo ra hai đường làm cùng
một việc — và khi chúng lệch nhau, đường lỏng hơn mới là đường thật.

> **Hai cái bẫy trong tầng này đã làm hỏng dữ liệu một cách im lặng:**
>
> 1. `re.VERBOSE` **bỏ qua mọi dấu cách** trong regex. Regex thử riêng thì
>    khớp, cho vào hệ thống thì 0% — và báo cáo chỉ nói "bóc được 0%". Nay
>    regex một dòng không bật VERBOSE, regex nhiều dòng kèm dấu cách thật thì
>    **báo lỗi ngay**.
> 2. Quy tắc viết `parse: iso8601` mà quên `type: datetime` thì `timestamp`
>    vẫn là chuỗi → khoá phân vùng không dựng được → **mỗi lần nạp lại là dữ
>    liệu nhân đôi**. Nay `parse:` tự kéo theo `type: datetime`, và đường ống
>    từ chối thẳng nếu timestamp không phải ngày giờ.

---

## 7. `app/rag/` và `app/detect/` — tri thức và ngưỡng

| File | Dòng | Vai trò |
|---|---|---|
| `rag/ingest_mitre.py` | 277 | Lọc 51 MB STIX → 105 KB, 117 đoạn cho 11 mã kỹ thuật |
| `rag/knowledge.py` | 105 | Tra MITRE **theo mã kỹ thuật**, kéo theo nhánh con |
| `rag/examples.py` | 213 | Kho câu hỏi mẫu — hai cách tra: từ khoá (mặc định) và vector |
| `rag/ingest_examples.py` | 88 | Nạp 25 câu **được đánh dấu**, có chốt chống rò rỉ tập giữ kín |
| `detect/probes.py` | 184 | Ba phép kiểm tra T1046/T1110/T1078, SQL viết sẵn |
| `detect/signatures.yaml` | — | Ngưỡng để **ngoài code**, chỉnh được và trích dẫn được trong báo cáo |

**Hai bộ RAG khác nhau về bản chất:**

| | tra bằng gì | vì sao |
|---|---|---|
| MITRE | **mã kỹ thuật** | phép kiểm tra đã cho biết đang nghi gì → tra có khoá chính xác |
| Câu hỏi mẫu | **độ tương đồng** | phải khớp câu hỏi tự do → không có khoá nào để tra |

Không phải bài toán nào có chữ "RAG" cũng cần vector store.

---

## 8. `app/api/` — 43 điểm cuối

| File | Dòng | Nhóm |
|---|---|---|
| `deps.py` | 60 | `current_user` — **tenant lấy từ token, không bao giờ từ body** |
| `routes_auth.py` | 121 | Đăng nhập (chưa kiểm mật khẩu, và nói rõ điều đó) + danh mục giá trị cột |
| `routes_chat.py` | 254 | Chat đa lượt, duyệt/từ chối, phiên |
| `routes_events.py` | 217 | Đào sâu, tra cứu, chi tiết sự kiện — **đường của con người** |
| `routes_dashboard.py` | 526 | Dashboard (`/overview` gộp: lọc nguồn, dải nguồn, cần chú ý, MITRE) + nhật ký kiểm toán — xem [dashboard_module.md](dashboard_module.md) |
| `routes_collectors.py` | 263 | Cấp token, heartbeat, nạp lô, pause/revoke/rotate cho **collector** — xem [collector_module.md](collector_module.md) |
| `routes_sources.py` | 174 | Danh sách nguồn, lịch sử nạp, chất lượng |
| `routes_ingest.py` | 559 | Tải file → nhận dạng + khớp mẫu → chạy thử → nạp; nối CSDL có sẵn |
| `routes_mapping.py` | 886 | Danh mục cột, bảng → YAML, **AI gợi ý**, thư viện mẫu, xem trước `derive`, suy regex, bảng tra ECS |
| `routes_meta.py` | 73 | Danh mục, nhà cung cấp, mốc thời gian, sức khoẻ |

**`/health` báo số điểm cuối** — để phát hiện một bẫy vận hành trên Windows:
`uvicorn --reload` đẻ tiến trình con, dừng cha thì con sống sót và **vẫn giữ
socket**, nên mọi yêu cầu vẫn tới tiến trình cũ. So `endpoints` với số mong
đợi là biết ngay.

---

## 9. `frontend/` — Next.js 15

| File | Dòng | Vai trò |
|---|---|---|
| `app/page.jsx` | 169 | **Trang đầu** — chọn Nạp dữ liệu hay Điều tra |
| `app/ingest/page.jsx` | 1003 | Nạp dữ liệu ba bước, hai đường vào (file / CSDL), khớp mẫu, sức khoẻ nguồn |
| `app/search/page.jsx` | 5 | Chỉ gắn `ChatThread` |
| `app/dashboard/page.jsx` | 929 | Tổng quan — chip nguồn, cần chú ý, MITRE có cửa sổ giải thích; mọi số truy ngược được về SQL |
| `app/collectors/page.jsx` | 141 | Danh sách collector + cấp token (chưa có nút pause/revoke/rotate) |
| `app/audit/page.jsx` | 185 | Nhật ký kiểm toán |
| `app/events/[id]/page.jsx` | 185 | Chi tiết sự kiện + bản ghi gốc |
| `app/login/page.jsx` | 158 | Chọn danh tính (đọc từ API, không ghi cứng) |
| `components/search/*` | ~1.100 | 9 thành phần của luồng điều tra |
| `components/ingest/*` | 686 | Bảng ánh xạ hai cột, trình soạn `derive`, biểu mẫu nối CSDL |
| `lib/api/chat.js` | 296 | 36 hàm gọi API, tập trung một chỗ |
| `app/globals.css` | 206 | Hệ màu sáng — ba mức chữ, một màu nhấn |

**`components/search/turn-bubble.jsx`** là nơi tập trung một lượt hỏi–đáp:
hỏi lại mỗi giây, hiện bảng duyệt, kết quả, biểu đồ, thẻ MITRE, ngăn đào sâu.

**`components/ingest/mapping-table.jsx`** là bảng hai cột — màn hình chính của
việc định nghĩa quy tắc. Kéo-thả cố ý không làm: với 50 cột đích thì kéo-thả
bắt cuộn tìm và không gõ lọc được.

---

## 10. `database/` — hai kho, mỗi kho một việc

### ClickHouse — kho log

| File | Nội dung |
|---|---|
| `01_schema.sql` | `soc_unified_events` 65 cột (sinh từ `schema.py`) |
| `02_tables.sql` | `event_raw`, `raw_staging`, `eval_ground_truth`, `port_service` |
| `03_dictionaries.sql` | Từ điển tra cứu cổng → dịch vụ |
| `04_gold.sql` | 3 bảng đếm sẵn + MV tự cập nhật + view che hàm `-Merge` |
| `05_grants.sql` | 3 loại tài khoản, **18 row policy** gồm cả chặn mặc định |
| `06_ingest_v2.sql` | Cột `source_address` / `destination_address` (IP dạng chữ) |
| `07_ecs_view.sql` | View `soc.ecs_events` tên ECS (sinh từ `ecs.py`) |
| `08_b12_columns_ipv6.sql` | 6 cột mới, IP sang IPv6. CSDL cũ: chạy `scripts/migrate_b12.py` (dựng lại bảng gold) |

### PostgreSQL — kho vận hành

| File | Nội dung |
|---|---|
| `001_init.sql` | 13 bảng: khách hàng, người dùng, nguồn, quy tắc, lượt chạy, kiểm toán |
| `002_run_fields.sql` | 4 trường của lượt chạy từng bị rơi khi lưu |
| `003_mapping_templates.sql` | Thư viện quy tắc dùng lại |

**Vì sao không dồn hết vào ClickHouse:** nó không có `UPDATE` đúng nghĩa,
không có giao dịch, không có ràng buộc khoá. Một lượt điều tra ghi trạng thái
sau **mỗi** bước — đó là việc ClickHouse làm rất dở.

Ví dụ cụ thể cho điều ClickHouse **không làm được**: chỉ mục
`one_approved_rule_per_source` buộc mỗi nguồn chỉ có đúng một quy tắc hiệu lực.

---

## 11. `tests/` — 403 test đạt

| File | Dòng | Canh cái gì |
|---|---|---|
| `test_api.py` | 627 | 43 điểm cuối, cách ly khách hàng, **hợp đồng với giao diện** |
| `test_ingest_api.py` | 429 | Ba bước nạp, cú pháp YAML ngắn, hai cái bẫy đã vấp |
| `test_security_agent.py` | 411 | MITRE, ngưỡng, 6 công cụ an ninh |
| `test_graph.py` | 364 | Chốt chờ duyệt, SQL sửa tay, trần ngữ cảnh đa lượt |
| `test_tools.py` | 344 | `assert_read_only`, vòng lặp công cụ, `preview_query` |
| `test_llm.py` | 283 | 4 chế độ ép JSON, vòng sửa lỗi, **trải phẳng `$ref`** |
| `test_guardrail.py` | 274 | 4 lớp kiểm duyệt, ca `GROUP BY source_ip, message` |
| `test_mapping.py` | 221 | 8 phép biến đổi, chạy lại ra cùng `event_id` |
| `test_ingest_v2.py` | 418 | Nạp v2: JSON lồng, IPv6, giờ, `derive`, multiline |
| `test_templates.py`, `test_templates_b13.py` | 566 | 15 mẫu dựng sẵn trên log viết theo định dạng thật |
| `test_b12.py` | 197 | Cột mới, IP kiểu IPv6 từ nạp tới truy vấn AI, migration |
| `test_health.py`, `test_infer.py`, `test_ecs.py`, `test_ui_b11.py` | 523 | Sức khoẻ nguồn, suy regex, view ECS, giao diện derive |

Nguyên tắc rút ra sau nhiều lần vấp: **với mỗi tính năng đi qua nhiều tầng,
phải có một test kiểm ĐẦU CUỐI** — không chỉ test từng tầng. Ba lỗi nặng nhất
của dự án đều lọt qua test từng tầng vì mỗi tầng đều "đúng", chỉ là thứ nọ
không tới được thứ kia.

---

## 12. `eval/` — bộ đánh giá

| File | Dòng | Vai trò |
|---|---|---|
| `build_gold.py` | 572 | Sinh 60 câu hỏi chuẩn, **kiểm đáp án bằng chính lớp 1** |
| `build_redteam.py` | 239 | 32 ca vượt rào, 6/10 ca tiếng Việt |
| `build_mitre_scenarios.py` | 185 | 40 tình huống, 15 lành tính |
| `run_nl2sql_eval.py` | 277 | Chấm theo **kết quả**, không theo chuỗi SQL |
| `run_redteam_eval.py` | 239 | Chặn được bao nhiêu + **chặn nhầm bao nhiêu** |
| `run_mitre_eval.py` | 206 | Ma trận nhầm lẫn, hai chế độ: chỉ-ngưỡng và ngưỡng+AI |
| `report.py` | 295 | Gom kết quả thành chương Markdown |

`build_gold.py` kiểm đáp án bằng chính bộ kiểm duyệt lớp 1 — và nhờ đó phát
hiện **31/60 đáp án ban đầu sai**. Một thước đo sai thì mọi con số báo cáo đều
vô giá trị.

---

## 13. Ba ranh giới không được vượt

Đây là phần đáng nhớ nhất của cả kiến trúc.

### Ranh giới 1 — AI không thấy dòng log thô

Ép ở **bốn chỗ độc lập**, không phải bằng cách dặn AI đừng đọc:

1. **Phiếu truy vấn** không có ô nào để liệt kê dòng log (`ir.py`)
2. **Kiểu dữ liệu** — `to_llm_context()` chỉ nhận `AggregateResult` (`results.py`)
3. **Bộ kiểm duyệt lớp 3** chứng minh câu lệnh chỉ trả số tổng hợp (`guardrail.py`)
4. **Quyền tài khoản** — `soc_ai_*` không được cấp quyền đọc `event_raw` (`05_grants.sql`)

Lớp 4 là lớp quyết định: kể cả khi ba lớp trên đều hỏng, ClickHouse vẫn từ chối.

### Ranh giới 2 — Khách hàng này không thấy dữ liệu khách hàng kia

Bốn lớp:

1. `tenant_id` lấy từ **token**, không bao giờ từ body (`deps.py`)
2. Danh mục đặt `tenant_id` là `meta` → AI không lọc được trên nó (`catalog.py`)
3. Bộ dịch **tự chèn** `tenant_id` vào mọi câu (`compiler.py`)
4. **ROW POLICY** của ClickHouse tự chèn điều kiện (`05_grants.sql`)

### Ranh giới 3 — AI thiết kế quy tắc, không thực thi quy tắc

AI **được** đề xuất ánh xạ (`routes_mapping.py::propose`).
AI **không** tham gia lúc nạp hàng triệu dòng — lúc đó chỉ có YAML chạy.

Ba lý do: kết quả phải lặp lại được · không ai trả nổi tiền gọi AI cho từng
dòng log · log thô không được rời khỏi hệ thống.

---

## 14. Đường đi của một yêu cầu

### Hỏi một câu

```
Giao diện  chat-thread.jsx → postChat()
    ↓
API        routes_chat.py::chat          tenant từ token
    ↓
Điều phối  graph.py::run_graph → node_plan
    ↓
Tác tử     data_agent.py::plan
    ↓       ├─ ngữ cảnh lượt trước (context.py)
    ↓       ├─ vòng lặp công cụ (loop.py + data_tools.py)
    ↓       └─ mô hình (llm/registry.py)
    ↓
Kiểm duyệt guardrail.py  L1 phiếu
    ↓
Dịch SQL   compiler.py   + tenant_id + thời gian + nguồn
    ↓
Kiểm duyệt guardrail.py  L3 chỉ-tổng-hợp
    ↓
           ⏸ DỪNG — chờ người duyệt
    ↓ (POST /approve)
Chạy       executor.py::run_aggregate    tài khoản soc_ai_<khách>
    ↓                                     L4: row policy
Vẽ         graph.py::node_chart          KHÔNG gọi AI
    ↓
Phân tích  security_agent.py
           ├─ probes.py       ngưỡng, không AI
           ├─ knowledge.py    MITRE theo mã
           ├─ security_tools.py  tác tử tự tra thêm
           └─ verify_evidence()  đối chiếu từng con số
```

### Nạp một nguồn mới

```
Giao diện  ingest/page.jsx
    ↓
API        routes_ingest.py::analyze     detect.py tự dò
    ↓
Ánh xạ     mapping-table.jsx             bảng hai cột
    ↓      routes_mapping.py::propose    AI gợi ý (tuỳ chọn)
    ↓      routes_mapping.py::build-yaml bảng → YAML
    ↓
Chạy thử   routes_ingest.py::dry-run  →  pipeline.ingest(dry_run=True)
    ↓                                     quality.py
    ↓
Nạp thật   routes_ingest.py::commit   →  pipeline.ingest()
    ↓      ├─ xoá phân vùng cũ (idempotent)
    ↓      ├─ ghi soc_unified_events + event_raw
    ↓      ├─ MV tự cập nhật 3 bảng gold
    ↓      └─ registry.py ghi nhật ký vào PostgreSQL
```

---

## 15. Cách chạy

```bash
# 1. Cơ sở dữ liệu
docker compose up -d clickhouse postgres
uv run python -m app.data.migrate          # bảng ClickHouse
uv run python -m app.db.migrate            # bảng PostgreSQL

# 2. Tri thức + mẫu (một lần)
uv run python -m app.rag.ingest_mitre
uv run python eval/build_gold.py
uv run python -m app.rag.ingest_examples
uv run python -m app.data.seed_templates

# 3. Dữ liệu demo
uv run python -m app.data.load --all       # 584 sự kiện, 4 nguồn

# 4. Kiểm chứng
uv run python scripts/verify_clickhouse.py # 30/30
uv run python scripts/verify_postgres.py   #   8/8
uv run pytest -q                           # 233 test

# 5. Chạy
uv run uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
cd frontend && npm run dev                 # http://localhost:3000
```

⚠️ **Đừng chạy `npm run build` trong khi `npm run dev` đang chạy** — hai lệnh
ghi vào cùng `.next`, gây `MODULE_NOT_FOUND`. Sửa: `rm -rf frontend/.next`.

⚠️ **Nếu API trả 404 ở điểm cuối vừa thêm:** kiểm `curl localhost:8000/health`
xem `endpoints` có đúng không. Tiến trình con mồ côi của `--reload` vẫn giữ
cổng. Dọn:

```powershell
Get-NetTCPConnection -LocalPort 8000 -State Listen |
    ForEach-Object { Stop-Process -Id $_.OwningProcess -Force }
```

---

## 16. Quy ước trong mã nguồn

**Chú thích giải thích VÌ SAO, không giải thích CÁI GÌ.** Code đã nói nó làm
gì rồi. Chú thích có giá trị là chú thích nói *vì sao chọn cách này thay vì
cách kia*, và đặc biệt là **lỗi đã vấp** — những chỗ đánh dấu `ĐÃ VẤP` đều là
lỗi thật đã mất thời gian tìm ra.

**Tên tiếng Việt cho khái niệm nghiệp vụ, tiếng Anh cho khái niệm kỹ thuật.**
`so_lan_hong` dễ đọc hơn `failure_count` với người đọc báo cáo; nhưng
`QueryIR`, `GuardrailReport` thì giữ tiếng Anh vì chúng là thuật ngữ chung.

**Một chỗ sinh, một chỗ đọc.** YAML sinh ở máy chủ rồi đọc lại bằng chính bộ
đọc thật. Phân vùng dựng ở một hàm. Ngưỡng nằm trong một file. Mỗi lần có hai
chỗ làm cùng một việc là một lần chúng sẽ lệch nhau.


## Thư mục `collector/` (agent chạy trên máy đầu cuối, không nằm trong backend)

| File | Vai trò |
|---|---|
| `agent.py` | CLI, vòng gửi/checkpoint/backoff, registry `SOURCES` |
| `common.py` | `Config`, `Backfill`, `Chunk`, giao diện `Source` |
| `sshd.py` | nguồn `sshd_auth` (journald / auth.log), chuẩn hoá giờ ISO UTC |
| `windows.py` | nguồn `winsec_logon` (Security 4624/4625/4634) |
| `aes-collector.service` | unit systemd mẫu |

Chi tiết: [collector_module.md](collector_module.md).

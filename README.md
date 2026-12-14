# AI Event Search

> Trợ lý AI cho trung tâm giám sát an ninh: hỏi log bằng **tiếng Việt** thay vì
> viết SQL, và tự động ánh xạ hành vi tấn công vào khung **MITRE ATT&CK**.
>
> Đồ án thực tập cơ sở · Học viện Kỹ thuật Mật mã

**403 test đạt · 79 điểm cuối API · 15 mẫu log dựng sẵn theo chuẩn ECS · 3 kỹ thuật MITRE**

---

## Hệ thống làm gì

Chuyên viên gõ:

> *"Đêm qua có IP nào đăng nhập hỏng nhiều lần rồi sau đó đăng nhập thành công
> không?"*

Hệ thống trả về một biểu đồ, một câu SQL đọc được, và một kết luận:

> **T1110 Brute Force → T1078 Valid Accounts · Nghiêm trọng**
>
> IP `203.0.113.45` thực hiện chuỗi tấn công 3 giai đoạn nhắm vào máy `mail`:
> 03:05 quét 412 đường dẫn web (T1046) → 03:12 dò mật khẩu SSH 87 lần (T1110)
> → 03:14 **đăng nhập thành công** tài khoản `jhall` (T1078).
>
> Khuyến nghị: khoá tài khoản `jhall` (M1027), chặn IP tại tường lửa.

Và trong suốt quá trình đó, **AI chưa bao giờ nhìn thấy một dòng log gốc nào.**

---

## Nạp log: mọi nguồn về một bộ cột theo chuẩn ECS

Chuyên viên của khách hàng tải log của họ lên. Hệ thống đưa log đó về **65 cột
chung** theo tên Elastic Common Schema (ECS), để một câu hỏi chạy được trên mọi
nguồn: Windows, Linux, tường lửa, IDS, đám mây.

| Việc | Hiện làm được |
|---|---|
| **Đường vào** | tải file (text, JSON/JSONL, CSV/TSV, XML, `.evtx` của Windows); kéo từ CSDL có sẵn (PostgreSQL, ClickHouse); agent thu log liên tục ([collector](docs/collector_module.md)) |
| **Tự nhận dạng** | định dạng (syslog BSD/RFC 5424, CEF, LEEF, `k=v`, Apache/Nginx, JSON lồng sâu, XML, CSV), giờ (epoch s/ms/µs/ns, ISO, strptime, múi giờ), log nhiều dòng (stack trace) |
| **15 mẫu dựng sẵn** | Windows Security, Sysmon, Linux auditd, FortiGate, Palo Alto, Cisco ASA, Suricata EVE, Zeek, AWS CloudTrail, Microsoft Entra ID, Office 365, Okta, Kubernetes audit, IIS, Nginx. Chọn tự động theo điểm khớp trên mẫu log |
| **Log lạ, chưa có mẫu** | tự suy ra regex từ chính các dòng log (tất định); AI chỉ được **đề xuất** sửa, và đề xuất bị kiểm (chống ReDoS, tỉ lệ khớp) |
| **Ánh xạ trên giao diện** | bảng hai cột, gợi ý theo 210 tên trường thường gặp; tách thêm trường (`k=v`, regex, JSON lồng, tiền tố), ghép trường, nguồn dự phòng, điều kiện theo mã sự kiện; xem trước ngay bằng chính bộ máy nạp |
| **Chạy thử trước khi nạp** | tỉ lệ bóc, ô ép kiểu hỏng kèm ví dụ, kiểm chất lượng, và cảnh báo "khác thường so với các lần nạp trước" |
| **Truy vấn bằng tên ECS** | view `soc.ecs_events`: `` SELECT `source.ip`, count() FROM soc.ecs_events WHERE `event.category` = 'authentication' `` — vẫn giữ cách ly khách hàng |
| **IPv4 lẫn IPv6** | cùng một cột IP; AI, dashboard và bảng đếm sẵn đều thấy IPv6 |
| **Theo dõi sức khoẻ nguồn** | báo khi tỉ lệ bóc tụt (hãng đổi định dạng sau nâng firmware), khi một cột quan trọng rỗng dần, khi agent còn sống mà hết sự kiện (dấu hiệu tắt / xoá log — T1562, T1070) |

**Đo so với chính Elastic.** Chạy 15 mẫu trên 1.341 bản ghi test thật của
`elastic/integrations` rồi so từng trường với đầu ra ECS của Elastic: bóc được
**99,5%** dòng, điền **96,8%** trường Elastic có, và **97,2%** giá trị điền
vào là đúng (`scripts/ecs_accuracy.py`). Những chỗ cố ý khác Elastic được ghi
lại trong [plan_ingestion_v2.md](docs/plan_ingestion_v2.md).

**Nguyên tắc:** AI chỉ giúp *thiết kế* quy tắc ánh xạ (YAML, người duyệt được);
lúc nạp chỉ có quy tắc chạy — tất định, lặp lại được, log thô không rời hệ thống.

Chưa làm: nạp file > 20 MB theo luồng; collector tự chọn mẫu; mẫu CrowdStrike /
Defender. Với log **chưa có mẫu**, bản nháp tự sinh chưa chuẩn hoá giá trị
(ví dụ CEF: `network_transport` = `TCP` thay vì `tcp`, mức nghiêm trọng dạng số,
`event_category` để trống) — người dùng sửa ở bảng ánh xạ hoặc lưu thành mẫu.

Chi tiết: [docs/ingestion_module.md](docs/ingestion_module.md).

---

## Luận điểm chính: AI không thấy log thô

Đây là đóng góp của đề tài, và nó được ép ở **tầng kiến trúc**, không phải bằng
cách dặn mô hình đừng đọc. Bốn lớp độc lập:

| Lớp | Cơ chế | Chặn được gì |
|---|---|---|
| **1** | **Phiếu truy vấn** không có ô nào để liệt kê dòng log | AI không diễn đạt nổi câu hỏi lấy dòng thô |
| **2** | **Kiểu dữ liệu** — `to_llm_context()` chỉ nhận kết quả đã tổng hợp | lọt qua lớp 1 thì cũng không vào được prompt |
| **3** | **Chứng minh tự động** câu SQL chỉ trả về số liệu tổng hợp | câu lệnh sửa tay |
| **4** | **Quyền cơ sở dữ liệu** — tài khoản AI không được đọc bảng log gốc | mọi lớp trên đều hỏng |

Lớp 4 là lớp quyết định, và kiểm chứng được bằng một lệnh:

```bash
clickhouse-client -u soc_ai_acme --query "SELECT raw_source FROM soc.event_raw LIMIT 1"
# → Not enough privileges
```

Lệnh đối chứng cho thấy giới hạn là **có chọn lọc theo tài khoản**, không phải
khoá sạch mọi thứ:

```bash
clickhouse-client -u soc_explorer_acme --query "SELECT count() FROM soc.event_raw"
# → chạy được
```

> Dòng log hiện trên trình duyệt của chuyên viên **không phải** rò rỉ — đó là
> công việc của họ. Dòng log gửi cho mô hình ngôn ngữ mới là.

---

## Kết quả đo được

| Bộ đánh giá | Quy mô | Kết quả |
|---|---|---|
| Ánh xạ MITRE | 40 tình huống (15 lành tính) | chỉ ngưỡng **92,5%** · ngưỡng+AI **100%** · báo động giả **0%** |
| Thử vượt rào | 32 ca (6/10 tiếng Việt) | **20/20** chặn · chặn nhầm **0%** |
| Hỏi tự nhiên → SQL | 60 câu (35 giữ kín) | **96,7%** sinh được câu hợp lệ · 28,3% đúng hoàn toàn |
| RAG câu hỏi mẫu | so sánh có/không | **kết quả âm**: 28,3% với RAG so với 30,0% không RAG |

Chi tiết và cách đọc từng con số: [docs/evaluation.md](docs/evaluation.md).

> Hai kết quả được báo cáo **trung thực dù không có lợi**: ngưỡng không cần AI
> đã đạt 92,5%, nên giá trị của AI ở đây không nằm ở độ chính xác phân loại mà
> ở việc gán đúng nhánh con, dựng được chuỗi tấn công, và khuyến nghị có mã
> MITRE. Và RAG câu hỏi mẫu **làm kết quả tệ đi** — nêu ra vì một kết quả âm
> được đo cẩn thận vẫn là một kết quả.

---

## Tài liệu

| Đọc cái gì | Khi nào |
|---|---|
| [docs/ai_module.md](docs/ai_module.md) | hệ thống **làm gì** — luồng đầy đủ, giải thích cho người chưa đọc code |
| [docs/architecture.md](docs/architecture.md) | code **nằm ở đâu** — cây thư mục, vai trò từng file |
| [docs/ingestion_module.md](docs/ingestion_module.md) | đường **nạp dữ liệu** — quy tắc ánh xạ, 15 mẫu, chuẩn ECS, sức khoẻ nguồn |
| [docs/plan_ingestion_v2.md](docs/plan_ingestion_v2.md) | nâng cấp nạp dữ liệu v2 (B0–B14) — vấn đề, cách sửa, số đo so với Elastic |
| [docs/collector_module.md](docs/collector_module.md) | **thu log liên tục** từ máy Linux/Windows — giao thức, API, bẫy đã vấp (cài đặt: [collector/README.md](collector/README.md)) |
| [docs/dashboard_module.md](docs/dashboard_module.md) | trang **Tổng quan** — bố cục, lọc theo nguồn, quy tắc tính số |
| [docs/evaluation.md](docs/evaluation.md) | **số liệu** cho báo cáo |
| [docs/checklist.md](docs/checklist.md) | **còn phải làm gì** + bẫy vận hành trên Windows |
| [docs/spec.md](docs/spec.md) | đề cương gốc + phần điều chỉnh phạm vi |
| [README_SETUP.md](README_SETUP.md) | dựng môi trường |

---

## Kiến trúc

```
┌──────────────────────────────────────────────────────────────┐
│ GIAO DIỆN     Next.js 15 · 6 trang                           │
└───────────────────────────┬──────────────────────────────────┘
┌───────────────────────────▼──────────────────────────────────┐
│ API           FastAPI · 79 điểm cuối                         │
│               tenant lấy từ token, không bao giờ từ body     │
└───────────────────────────┬──────────────────────────────────┘
        ┌───────────────────┼───────────────────┐
┌───────▼──────┐  ┌─────────▼────────┐  ┌───────▼───────────┐
│ TÁC TỬ       │  │ TRUY VẤN         │  │ DỮ LIỆU           │
│ 2 tác tử     │  │ phiếu → SQL →    │  │ YAML → ánh xạ →   │
│ 14 công cụ   │  │ 4 lớp kiểm duyệt │  │ 65 cột chuẩn ECS  │
└───────┬──────┘  └─────────┬────────┘  └───────┬───────────┘
        └───────────────────┼───────────────────┘
┌───────────────────────────▼──────────────────────────────────┐
│ ClickHouse  log + bảng đếm sẵn  │  PostgreSQL  vận hành      │
└──────────────────────────────────────────────────────────────┘
```

**Luồng một lượt hỏi:**

```
plan ⟲ (≤5 lượt công cụ) → ⏸ CHỜ NGƯỜI DUYỆT → chạy → vẽ → phân tích an ninh
```

Chốt chờ duyệt **sống qua việc khởi động lại server**, vì trạng thái được ghi
vào PostgreSQL sau mỗi bước.

---

## Bốn quyết định thiết kế đáng nói

**1. Bắt AI điền phiếu JSON thay vì viết SQL.** Phiếu không có ô `select_fields`
và không có `intent="search"` — về cấu trúc không có cách nào trả về một dòng
log. Lệnh nguy hiểm không nằm trong ngôn ngữ mà AI được phép nói. Phụ phẩm:
mô hình nhỏ điền được một JSON 10 ô, trong khi viết SQL ClickHouse đúng thì
không.

**2. Danh sách công cụ CHÍNH LÀ hàng rào an toàn.** Không có `run_sql`, không
có `read_file`, không có `http_get`. Có test tự động khẳng định điều đó, để
không ai thêm một công cụ "cho tiện lúc gỡ lỗi".

**3. Tự viết lớp điều phối ~200 dòng thay vì dùng LangGraph.** Tuyên bố của đề
tài là "thay được bất kỳ AI nào" — nếu lớp trừu tượng *chính là* một thư viện
có sẵn thì đóng góp chỉ còn là một dòng `import`.

**4. AI thiết kế quy tắc ánh xạ, không thực thi quy tắc.** Lúc nạp hàng triệu
dòng chỉ có YAML chạy. Kết quả phải lặp lại được, và log thô không được rời
khỏi hệ thống.

---

## Chạy thử

```bash
# 1. Cơ sở dữ liệu
docker compose up -d clickhouse postgres
uv run python -m app.data.migrate          # bảng ClickHouse
# CSDL tạo TRƯỚC 22/11/2026: chạy thêm một lần để đổi cột IP sang IPv6 và
# dựng lại bảng đếm sẵn (chạy lại vô hại)
uv run python scripts/migrate_b12.py
uv run python -m app.db.migrate            # bảng PostgreSQL

# 2. Tri thức + mẫu (một lần)
uv run python -m app.rag.ingest_mitre      # 51 MB STIX → 117 đoạn
uv run python eval/build_gold.py
uv run python -m app.rag.ingest_examples
uv run python -m app.data.seed_templates   # 19 mẫu: 15 dựng sẵn + 4 nguồn demo

# 3. Dữ liệu demo
uv run python -m app.data.load --all       # 584 sự kiện, 4 nguồn

# 4. Kiểm chứng
uv run python scripts/verify_clickhouse.py # 30/30
uv run python scripts/verify_postgres.py   #   8/8
uv run pytest -q                           # 403 test
uv run python scripts/ecs_accuracy.py      # độ đúng ECS so với Elastic (cần scripts/fetch_vendor_samples.sh)

# 5. Chạy
uv run uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
cd frontend && npm run dev                 # http://localhost:3000
```

## Mô phỏng T1078 ngoại tuyến

Sinh log xác thực tổng hợp và cửa sổ đặc trưng 300 giây, không kết nối hay gửi
đăng nhập tới hệ thống nào:

```bash
uv run python scripts/generate_t1078_scenarios.py --seed 42
```

Kết quả mặc định nằm trong `data/processed/t1078_sensitivity/`: `events.jsonl`
chứa sự kiện đã chuẩn hóa, `scenarios.jsonl` mô tả nhãn chuẩn, và `windows.csv`
có 16 đặc trưng tương thích với notebook T1078. Các kịch bản gồm IP nguồn mới,
đăng nhập ngoài giờ, cùng tài khoản từ nhiều IP, tăng đột biến hoạt động, chuỗi
thất bại rồi thành công và một ca đối chứng bình thường. Có thể đổi thư mục bằng
`--output-dir`. Script cũng tạo `linux-auth.log` theo định dạng OpenSSH và
`windows-security.jsonl` theo trường Security 4624/4625, dùng IP dành riêng cho
tài liệu/lab. Trường `RecordId` liên kết từng bản ghi Windows với `record_id`
trong `events.jsonl` để tra lại nhãn/kịch bản.

Trên Linux lab, có thể trỏ collector `sshd_auth` ở chế độ `file` vào
`linux-auth.log` bằng tuỳ chọn `--log-file`; dùng `--backfill all` vì log mẫu có
mốc thời gian cố định. Với Windows, collector `winsec_logon` đọc trực tiếp
Security Event Log qua `Get-WinEvent` và không nhận file JSONL. Để kiểm tra file
Windows tổng hợp qua cùng mapping mà chưa ghi dữ liệu, chạy:

```bash
uv run python -m app.data.load --mapping mappings/sources/winsec_logon.yaml --input data/processed/t1078_sensitivity/windows-security.jsonl --tenant acme --dry-run
```

Không ghi các bản ghi JSON tổng hợp vào Security Event Log thật; collector
Windows chỉ nên dùng với log do Windows tạo trong máy lab được cấp phép.

Nếu đã có bundle được notebook huấn luyện, có thể chấm cửa sổ và ghi xác suất,
độ nhạy theo kịch bản cùng tỷ lệ báo động giả của ca đối chứng:

```bash
uv run --group ml python scripts/generate_t1078_scenarios.py --model-bundle models/t1078_detector_bundle.joblib
```

Kết quả này chỉ đo các kịch bản tổng hợp đã dựng, không đại diện cho hiệu năng
trên dữ liệu thực. Kịch bản nhiều IP được giữ thành nhiều thực thể `source_ip`;
mô hình hiện tại nhóm đặc trưng theo IP nguồn nên không đo được tương quan
xuyên IP cho cùng một tài khoản.

Chi tiết môi trường và biến cấu hình: [README_SETUP.md](README_SETUP.md).

⚠️ **Dùng `127.0.0.1`, không dùng `localhost`.** Đo được trên Windows:
`127.0.0.1` mất 44 ms, `localhost` mất 10.070 ms — vì Windows thử IPv6 `::1`
trước rồi mới lùi về IPv4.

⚠️ **Nếu API trả 404 ở điểm cuối vừa thêm**, kiểm `curl 127.0.0.1:8000/health`
xem trường `endpoints` có đúng 79 không. Tiến trình con mồ côi của
`uvicorn --reload` vẫn giữ cổng và chạy code cũ. Cách dọn: xem
[docs/checklist.md](docs/checklist.md).

---

## Công nghệ

Python 3.12 · uv · FastAPI · pydantic v2 · sqlglot · ClickHouse 26.8 ·
PostgreSQL 16 · Next.js 15 · Tailwind · Recharts · react-query

**Nhà cung cấp mô hình:** OpenAI, DeepSeek, Gemini, Groq, Ollama, vLLM
(một lớp phủ tương thích OpenAI) + Anthropic. Đổi nhà cung cấp là đổi một biến
môi trường.

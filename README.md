# AI Event Search

> Trợ lý AI cho trung tâm giám sát an ninh: hỏi log bằng **tiếng Việt** thay vì
> viết SQL, và tự động ánh xạ hành vi tấn công vào khung **MITRE ATT&CK**.
>
> Đồ án thực tập cơ sở · Học viện Kỹ thuật Mật mã

**233 test đạt · 43 điểm cuối API · 4 nguồn log · 3 kỹ thuật MITRE**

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
| [docs/ingestion_module.md](docs/ingestion_module.md) | đường **nạp dữ liệu** — quy tắc ánh xạ, AI gợi ý, thư viện mẫu |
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
│ API           FastAPI · 43 điểm cuối                         │
│               tenant lấy từ token, không bao giờ từ body     │
└───────────────────────────┬──────────────────────────────────┘
        ┌───────────────────┼───────────────────┐
┌───────▼──────┐  ┌─────────▼────────┐  ┌───────▼───────────┐
│ TÁC TỬ       │  │ TRUY VẤN         │  │ DỮ LIỆU           │
│ 2 tác tử     │  │ phiếu → SQL →    │  │ YAML → ánh xạ →   │
│ 14 công cụ   │  │ 4 lớp kiểm duyệt │  │ 57 cột chuẩn      │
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
uv run python -m app.db.migrate            # bảng PostgreSQL

# 2. Tri thức + mẫu (một lần)
uv run python -m app.rag.ingest_mitre      # 51 MB STIX → 117 đoạn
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

Chi tiết môi trường và biến cấu hình: [README_SETUP.md](README_SETUP.md).

⚠️ **Dùng `127.0.0.1`, không dùng `localhost`.** Đo được trên Windows:
`127.0.0.1` mất 44 ms, `localhost` mất 10.070 ms — vì Windows thử IPv6 `::1`
trước rồi mới lùi về IPv4.

⚠️ **Nếu API trả 404 ở điểm cuối vừa thêm**, kiểm `curl 127.0.0.1:8000/health`
xem trường `endpoints` có đúng 43 không. Tiến trình con mồ côi của
`uvicorn --reload` vẫn giữ cổng và chạy code cũ. Cách dọn: xem
[docs/checklist.md](docs/checklist.md).

---

## Công nghệ

Python 3.12 · uv · FastAPI · pydantic v2 · sqlglot · ClickHouse 26.8 ·
PostgreSQL 16 · Next.js 15 · Tailwind · Recharts · react-query

**Nhà cung cấp mô hình:** OpenAI, DeepSeek, Gemini, Groq, Ollama, vLLM
(một lớp phủ tương thích OpenAI) + Anthropic. Đổi nhà cung cấp là đổi một biến
môi trường.

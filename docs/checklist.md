# Checklist việc còn lại

> Viết cho nhóm làm đồ án. Cập nhật 20/09/2026.
>
> Sắp theo **thứ tự nên làm**, không phải theo mức độ to nhỏ. Việc ở trên chặn
> việc ở dưới.
>
> Ký hiệu: 🔴 bắt buộc để bảo vệ · 🟡 nên có · ⚪ nếu còn thời gian
>
> Kiến trúc và vai trò từng file: [architecture.md](architecture.md).

---

## Hiện trạng: cái gì chạy thật, cái gì chưa

Phải tách rõ, vì "có code" không đồng nghĩa với "dùng được":

| Phần | Mức | Ghi chú |
|---|---|---|
| Nạp log bằng dòng lệnh | ✅ **chạy thật** | 584 sự kiện, 4 nguồn, `python -m app.data.load --all` |
| Bộ máy ánh xạ YAML | ✅ **chạy thật** | 8 phép biến đổi, thêm nguồn mới không sửa Python |
| Phiếu truy vấn + 4 lớp kiểm duyệt | ✅ **chạy thật** | 20/20 ca vượt rào bị chặn, 0% chặn nhầm |
| Hai tác tử + MITRE | ✅ **chạy thật** | đã chạy end-to-end với gemma4:31b |
| Chat đa lượt | ✅ **chạy thật** | đã sửa: ngữ cảnh trước đó **không tới được** mô hình |
| Dashboard, Audit, trang sự kiện | ✅ **chạy thật** | `mock-data.js` đã XOÁ, có test CI chặn quay lại |
| **Tải log lên qua web** | ✅ **chạy thật** | ba bước: phân tích → chạy thử → nạp |
| **Nối cơ sở dữ liệu có sẵn** | ✅ **chạy thật** | PostgreSQL / ClickHouse, kéo về rồi ánh xạ |
| **AI gợi ý ánh xạ** | ✅ **chạy thật** | `POST /api/mapping/propose`, có chip độ tin cậy |
| **Thư viện mẫu ánh xạ** | ✅ **chạy thật** | 5 mẫu dựng sẵn, dùng lại cho nhiều nguồn |
| Số liệu đầy đủ cho báo cáo | ⚠️ **một phần** | MITRE + redteam xong; NL2SQL cần chạy thêm |

**Câu nói trung thực nhất về hiện trạng:** *cả ba đường — nạp dữ liệu, điều
tra, đánh giá — đều chạy end-to-end trên dữ liệu thật. Phần còn thiếu là số
liệu so sánh giữa các nhà cung cấp mô hình, và xác thực thật.*

---

## ✅ Đợt 1 — Dữ liệu "có thật" trong hệ thống — XONG

- [x] Bộ nạp ghi lại việc nó vừa làm (`app/data/registry.py`)
      → `data_sources` 4 · `mapping_rules` 4 · `ingest_jobs` 4 · `dq_results` 27 · `collectors` 4
- [x] `GET /api/sources`, `/api/sources/{id}`, `/api/ingest/jobs`,
      `/api/ingest/jobs/{id}/quality`
- [x] `source_systems` luồn qua API → graph → tác tử → **bộ dịch SQL tự chèn**
- [x] Đối chiếu nguồn với khách hàng trước khi dùng (nguồn lạ → 400)
- [x] Hộp chọn nguồn trên màn hình hỏi đáp
- [x] Test: chọn `sshd_auth` thì SQL có `source_system IN ('sshd_auth')`

## ✅ Đợt 2 — Bỏ dữ liệu giả — XONG

- [x] 5 điểm cuối dashboard, đều neo "bây giờ" theo sự kiện mới nhất
- [x] `GET /api/audit` — bảng `audit_log` nay hiện dữ liệu thật
- [x] Trang chi tiết sự kiện đọc `GET /api/events/{id}` + bản ghi gốc
- [x] **Xoá hẳn** `mock-data.js` và 5 component dashboard mồ côi
- [x] Hai test CI chặn dữ liệu giả quay lại

## ✅ Đợt 3 — Nạp dữ liệu qua web — XONG

Đây từng là "ingest chưa xong" theo nghĩa sản phẩm: kỹ thuật đã xong nhưng
thiếu đường cho người dùng đi vào. Nay đã có.

### 3.1 Ba bước, một đường ống

- [x] `POST /api/ingest/analyze` — nhận file, tự dò định dạng, suy ra trường
- [x] `POST /api/ingest/dry-run` — chạy thử, hiện bảng trước/sau + chất lượng
- [x] `POST /api/ingest/commit` — nạp thật, ghi nhật ký vào PostgreSQL
- [x] **Một đường ống duy nhất** (`app/data/pipeline.py`) cho cả dòng lệnh,
      tải file và nối CSDL — không có hai đường code làm cùng một việc

### 3.2 Định nghĩa quy tắc ánh xạ

- [x] Bảng hai cột (`mapping-table.jsx`) — trái là trường của khách kèm giá trị
      mẫu thật, phải là hộp chọn cột đích gom theo nhóm
- [x] `GET /api/mapping/columns` — danh mục cột đích, ẩn cột hệ thống
- [x] `POST /api/mapping/build-yaml` — bảng → YAML, đọc lại bằng **chính bộ đọc
      thật** nên không lệch được
- [x] `POST /api/mapping/propose` — **AI gợi ý**, có chip phân biệt "AI" với
      "luật" và mức tin cậy cao/vừa/thấp
- [x] Chế độ nâng cao: biến đổi, đổi giá trị, định dạng giờ

### 3.3 Thư viện mẫu dùng lại

- [x] `GET/POST/DELETE /api/mapping/templates` + bảng `mapping_templates`
- [x] 5 mẫu dựng sẵn (`app/data/seed_templates.py`): 1 mẫu trắng có chú thích
      đầy đủ + 4 quy tắc đang chạy thật
- [x] Mẫu dùng được cho **nhiều nguồn** — đó là khác biệt với quy tắc gắn cứng
      vào một nguồn

### 3.4 Nối cơ sở dữ liệu có sẵn

- [x] `POST /api/ingest/db-preview` + `/db-import` — PostgreSQL, ClickHouse
- [x] `db-form.jsx` giải thích **vì sao kéo về** chứ không truy vấn thẳng: hàm
      `postgresql()`/`url()` đã bị lớp 2 cấm, và truy vấn thẳng thì không có
      danh mục cột để cưỡng chế luật chỉ-tổng-hợp

### 3.5 Trang đầu

- [x] Vào web là trang chọn: **Nạp dữ liệu** hay **Điều tra**
- [x] Thẻ đổi nội dung theo việc đã có nguồn nào chưa

---

## Đợt 4 — Số liệu cho báo cáo 🔴

Phần duy nhất còn chặn việc bảo vệ.

### Đã có

- [x] MITRE: ngưỡng **92,5%** · ngưỡng+AI **100%** · báo động giả **0%**
- [x] Redteam: **20/20** chặn, **0%** chặn nhầm
- [x] NL2SQL: 28,3% đúng hoàn toàn, **96,7%** sinh được câu hợp lệ
- [x] RAG: kết quả **âm** — 28,3% có RAG so với 30,0% không RAG

### Còn lại

- [ ] Chạy NL2SQL với **nhà cung cấp thứ hai** — đây là bằng chứng cho lớp
      trừu tượng LLM, không có thì tuyên bố "thay được bất kỳ AI nào" chỉ là
      lời nói
- [ ] `eval/run_redteam_eval.py --with-llm` — 12 ca còn lại cần gọi mô hình
- [ ] `app/data/coverage.py` — bảng M1…M4 🟡
- [ ] `uv run python eval/report.py > docs/evaluation.md`

⚠️ Một lỗi ngữ nghĩa đã quan sát được, cần đo xem phổ biến đến đâu: tác tử đặt
`WHERE successes > 0 AND failures > 0` trên bảng đếm-theo-phút, nên chỉ giữ
những phút có **cả hai** — ra 30 thay vì 87. Đúng ra phải dùng `HAVING` trên số
đã cộng.

**Ước lượng: 1 ngày** (phần lớn là chờ chạy).

---

## Đợt 5 — Đánh bóng ⚪

- [ ] Đăng nhập thật (JWT) — sửa `routes_auth.py::login` và `deps.py::current_user`
- [ ] **Xoá `GET /api/auth/users`** khi gắn JWT — liệt kê tài khoản cho người
      chưa đăng nhập là lỗ hổng, không phải tiện ích
- [ ] Xuất CSV kết quả
- [ ] SSE thay cho hỏi-lại-mỗi-giây
- [x] Theo dõi sức khoẻ nguồn log: dải nguồn + "Cần chú ý" ở dashboard hiện collector online/im lặng
      (`collectors.last_seen_at`); chi tiết ở [collector_module.md](collector_module.md)
- [ ] Trang `/collectors`: nút tạm dừng / thu hồi / xoay token (API đã có)
- [ ] Hướng dẫn chạy agent như dịch vụ Windows; khoá khi hai agent dùng chung `state.json`
- [x] **Người dùng chọn mô hình trên giao diện** — khoá vẫn ở `.env`, máy chủ
      tự tra theo nhà cung cấp; giao diện không bao giờ thấy khoá
- [ ] Chạy thử nhà cung cấp Anthropic với khoá thật — lớp
      `AnthropicProvider` **đã viết** (`app/llm/openai_compat.py`) và registry
      đã nhận `kind="anthropic"`, nhưng chưa gọi lần nào với khoá thật

⚠️ Xác thực hiện **KHÔNG kiểm mật khẩu**, và điểm cuối nói thẳng điều đó qua
trường `auth_mode`. Để nguyên có chủ đích: đề tài tập trung vào ranh giới dữ
liệu, không phải xác thực, và bốn lớp cách ly khách hàng hoạt động độc lập với
cách token được cấp. Một form giả vờ kiểm mật khẩu còn tệ hơn — người xem demo
sẽ tưởng có xác thực thật.

---

## Tổng thời gian

| Đợt | Nội dung | Ngày | Mức |
|---|---|---|---|
| ~~1~~ | ~~Dữ liệu có thật + chọn nguồn~~ | ✅ xong | 🔴 |
| ~~2~~ | ~~Bỏ dữ liệu giả~~ | ✅ xong | 🔴 |
| ~~3~~ | ~~Nạp dữ liệu qua web~~ | ✅ xong | 🟡 |
| 4 | Số liệu báo cáo | 1 | 🔴 |
| 5 | Đánh bóng | — | ⚪ |

**Còn lại để bảo vệ: đợt 4 (1 ngày).**

**233 test đạt · 43 điểm cuối · 6 trang đều trả 200.**

---

## Bẫy vận hành trên Windows — đọc trước khi gỡ lỗi 404

**Triệu chứng:** giao diện nhận 404 ở những điểm cuối vừa được thêm, mà log
của server thì sạch bong.

**Nguyên nhân:** `uvicorn --reload` và `next dev` đều đẻ tiến trình con. Ctrl+C
hoặc `taskkill /IM uvicorn.exe` giết tiến trình **cha**, nhưng **con sống sót
và vẫn giữ socket**. Lần chạy sau, server mới bind được (Windows cho phép)
nhưng mọi yêu cầu vẫn tới tiến trình **cũ** — đang chạy code cũ.

Đã mất khá nhiều thời gian mới nhìn ra, vì mọi dấu hiệu đều chỉ sai hướng:
code đúng, test đạt, server mới báo "Application startup complete".

**Cách phát hiện trong 5 giây:**

```bash
curl -s http://127.0.0.1:8000/health
# {"endpoints": 43, "started_at": "..."}   <- so với số bạn mong đợi
```

**Cách dọn:**

```powershell
Get-NetTCPConnection -LocalPort 8000 -State Listen |
    ForEach-Object { Stop-Process -Id $_.OwningProcess -Force }
Get-Process node | Stop-Process -Force     # cho frontend
```

Next.js còn báo thẳng `Port 3000 is in use ... using available port 3001` —
đọc dòng đó thay vì mặc định trình duyệt đang xem cổng 3000.

**Và không bao giờ chạy `npm run build` trong khi `npm run dev` đang chạy** —
hai lệnh ghi vào cùng `.next`, gây `MODULE_NOT_FOUND` và `Cannot find module
'./611.js'`. Cách sửa: `rm -rf frontend/.next` rồi chạy lại một lệnh thôi.

**`localhost` chậm 10 giây mỗi kết nối trên Windows.** Đo được: `127.0.0.1` mất
44 ms, `localhost` mất 10.070 ms — vì Windows thử IPv6 `::1` trước, chờ hết
thời gian, rồi mới lùi về IPv4. Mọi cấu hình trong dự án dùng `127.0.0.1`.

---

## Tám lỗi đã sửa — ghi lại vì cùng một dạng

Tất cả đều là **tính năng trông như đang chạy nhưng không chạy**, và không cái
nào báo lỗi:

| Lỗi | Triệu chứng | Nguyên nhân |
|---|---|---|
| Hỏi "IP đó" không hiểu | giao diện vẫn hiện "dựa trên lượt 1 · 203.0.113.45" | `render_for_prompt()` **chưa bao giờ được gọi** — ngữ cảnh lưu và hiện, nhưng không vào prompt |
| Duyệt xong màn hình đứng im, bấm lại thì 409 | không có thông báo nào | `awaiting_approval` nằm trong danh sách trạng thái nghỉ nên giao diện **ngừng hỏi lại** ngay sau khi duyệt |
| Tác tử an ninh không ra kết luận | trông như "mô hình kém" | schema gửi cho mô hình là `{"$ref": ...}`, mô hình **không thấy tên trường** nên đoán mò |
| `verify_postgres.py` hỏng sau khi bộ nạp ghi nhật ký | trùng khoá `(source_id, version)` | script dùng `source_key='sshd_auth'` — **đúng tên nguồn thật**. Đoạn dọn dẹp cuối script còn **xoá luôn nguồn thật và quy tắc ánh xạ thật** |
| Regex khớp khi thử riêng, 0% trong hệ thống | báo cáo chỉ nói "bóc được 0%" | `re.VERBOSE` **bỏ qua mọi dấu cách** trong mẫu |
| Nạp lại là dữ liệu nhân đôi | không có dấu hiệu nào | `parse: iso8601` thiếu `type: datetime` → `timestamp` vẫn là chuỗi → khoá phân vùng không dựng được → mất tính idempotent |
| `event_raw` nhân bản mỗi lần nạp lại | `count()` gấp 5 lần `uniqExact(event_id)` | `load.py` giữ **bản sao riêng** của logic ghi, không gọi `pipeline.ingest()`. Bản ở pipeline xoá phân vùng `event_raw`, bản sao thì không |
| Đường web lệch 7 tiếng so với dòng lệnh | cùng file log, hai mốc thời gian | **cùng nguyên nhân**: hai bản `to_utc()`, bản đã sửa ở `load.py` còn bản sao ở `pipeline.py` vẫn `.replace(tzinfo=None)` |

**Bài học chung:** lỗi im lặng nguy hiểm hơn lỗi ồn ào. Chúng chỉ lộ ra khi có
người **dùng thật** — không test nào bắt được, vì test đều kiểm "hàm trả về
đúng không", chứ không kiểm "thứ đó có thật sự tới nơi cần tới không".

Hai nguyên tắc rút ra:

1. **Với mỗi tính năng đi qua nhiều tầng, phải có một test kiểm đầu cuối** —
   không chỉ test từng tầng. Ba lỗi nặng nhất đều lọt qua test từng tầng vì mỗi
   tầng đều "đúng", chỉ là thứ nọ không tới được thứ kia.
2. **Khi một mô hình lớn sai lặp đi lặp lại ở cùng một chỗ, nghi ngờ đầu tiên
   nên là "nó không nhìn thấy thứ mình tưởng nó nhìn thấy"** — chứ không phải
   "mô hình này kém". Lỗi `$ref` mất nhiều thời gian đúng vì nghi sai hướng.
3. **Hai đường code làm cùng một việc thì sẽ lệch nhau — và đường lỏng hơn mới
   là đường thật.** Tài liệu của chính dự án đã viết câu đó, mà `load.py` vẫn
   giữ một bản sao của logic ghi suốt một thời gian dài, đẻ ra hai lỗi im lặng
   cùng lúc. Cách sửa đúng không phải vá thêm một dòng vào bản sao, mà là
   **xoá bản sao đi**.
4. **Phép thử nhìn vào tầng đã đúng thì không thấy tầng đang sai.** Đã có test
   "nạp lại thì ghi đè", nhưng nó chỉ đếm `soc_unified_events` — đúng cái bảng
   vốn đã idempotent. Nay đếm cả hai bảng, và đếm bằng `uniqExact` để phân biệt
   "nhân bản" với "có nhiều dữ liệu".

Và hai lần **"sai ở bộ đề trông y hệt sai ở hệ thống"**: MITRE F1 0,57 hoá ra
do nhãn của chính tôi sai (`BETWEEN` tính cả ô cuối), và 31/60 đáp án của bộ
câu hỏi chuẩn không hợp lệ — phát hiện được vì bộ sinh đề tự kiểm đáp án bằng
chính lớp 1 của hàng rào.

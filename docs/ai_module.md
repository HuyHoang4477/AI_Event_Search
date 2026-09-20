# Module AI — mô tả đầy đủ

> Tài liệu này viết cho người chưa đọc code. Mọi thuật ngữ đều được giải thích
> ngay chỗ dùng lần đầu. Bảng tra thuật ngữ ở [mục 11](#11-bảng-tra-thuật-ngữ).
>
> Cập nhật: 20/09/2026 · Trạng thái: **đủ cả bốn mảng**, 233 test đạt.
> Bộ đánh giá đã chạy và có số: xem [evaluation.md](evaluation.md).
>
> Tài liệu này giải thích hệ thống **làm gì**. Muốn biết **code nằm ở đâu** —
> cây thư mục, vai trò từng file — đọc [architecture.md](architecture.md).
> Muốn biết **còn phải làm gì** — đọc [checklist.md](checklist.md).
> Riêng đường nạp dữ liệu: [ingestion_module.md](ingestion_module.md).

---

## 1. Module AI làm gì

Một câu: **cho phép chuyên viên an ninh hỏi log bằng tiếng Việt thay vì viết
SQL, và tự động chỉ ra hành vi đó ứng với kỹ thuật tấn công nào.**

Ví dụ thật, chạy được ngay bây giờ:

```
Hỏi:      "IP nào đăng nhập hỏng nhiều lần rồi sau đó đăng nhập thành công?"

Trả lời:  203.0.113.45 → 87 lần hỏng, 1 lần thành công, trên máy mail
          Kết luận: T1078 Valid Accounts — tài khoản jhall đã bị chiếm
          Mức độ: Nghiêm trọng
          Khuyến nghị: khoá tài khoản jhall (M1027), chặn IP tại tường lửa
```

Điều đáng nói không nằm ở câu trả lời, mà ở chỗ: **trong suốt quá trình đó, AI
chưa bao giờ nhìn thấy một dòng log gốc nào.** Nó chỉ nhận tên cột và con số đã
đếm sẵn. Đây là luận điểm chính của đề tài, và nó được ép ở tầng kiến trúc chứ
không phải bằng cách dặn AI đừng đọc.

---

## 2. Bức tranh tổng thể

```
                   ┌─────────────────────────────────────────┐
   Chuyên viên ───▶│  1. TÁC TỬ DỮ LIỆU                      │
   gõ câu hỏi      │     hiểu câu hỏi → điền "phiếu truy vấn"│
   tiếng Việt      └────────────────┬────────────────────────┘
                                    │  phiếu JSON
                   ┌────────────────▼────────────────────────┐
                   │  2. BỘ DỊCH SQL   (máy làm, không AI)   │
                   └────────────────┬────────────────────────┘
                                    │  câu SQL
                   ┌────────────────▼────────────────────────┐
                   │  3. BỘ KIỂM DUYỆT 4 LỚP                 │
                   └────────────────┬────────────────────────┘
                                    │
                   ┌────────────────▼────────────────────────┐
                   │  4. ⏸ DỪNG — CHỜ NGƯỜI DUYỆT            │
                   │     chuyên viên: Duyệt / Sửa / Từ chối  │
                   └────────────────┬────────────────────────┘
                                    │
                   ┌────────────────▼────────────────────────┐
                   │  5. CHẠY trên ClickHouse → VẼ BIỂU ĐỒ   │
                   └────────────────┬────────────────────────┘
                                    │  số liệu đã tổng hợp
                   ┌────────────────▼────────────────────────┐
                   │  6. TÁC TỬ AN NINH                      │
                   │     đối chiếu MITRE → kết luận          │
                   └─────────────────────────────────────────┘
```

**"Tác tử" (agent)** là gì: một chương trình dùng AI để tự quyết định các bước
cần làm, thay vì chạy theo kịch bản cố định. Ở đây có hai tác tử: một lo phần
*hiểu câu hỏi và dựng truy vấn*, một lo phần *phân tích an ninh*. Chúng làm hai
việc khác hẳn nhau nên tách ra thì mỗi cái đơn giản hơn và dễ kiểm tra hơn.

---

## 3. Đi theo một câu hỏi từ đầu đến cuối

### Bước 1 — Tác tử dữ liệu hiểu câu hỏi

Thay vì bảo AI "viết câu SQL đi", hệ thống bắt AI **điền một tờ phiếu**:

```json
{
  "intent": "topn",
  "table": "v_auth_1m",
  "metrics": [
    {"agg": "sum", "field": "failures",  "alias": "hong"},
    {"agg": "sum", "field": "successes", "alias": "duoc"}
  ],
  "dimensions": ["source_ip", "host_name"],
  "time_range": {"kind": "relative", "last": "24h"},
  "having": [{"metric_alias": "hong", "op": "gte", "value": 20}],
  "chart": {"type": "bar", "x": "source_ip", "y": ["hong"]},
  "explanation": "Đếm số lần đăng nhập hỏng và thành công theo từng IP nguồn"
}
```

Đọc phiếu này như đọc một biểu mẫu: *đếm gì* (`metrics`), *gom theo cái gì*
(`dimensions`), *trong khoảng nào* (`time_range`), *lọc ra cái nào*
(`having`), *vẽ biểu đồ kiểu gì* (`chart`).

**Vì sao bắt điền phiếu thay vì cho viết SQL thẳng — bốn lý do:**

1. **An toàn từ gốc.** Ô `table` chỉ nhận vài giá trị định sẵn, và bắt buộc
   phải có ít nhất một phép đếm. Phiếu này **không có ô nào để liệt kê dòng
   log**. Nghĩa là lệnh nguy hiểm không nằm trong "ngôn ngữ" mà AI được phép
   nói — chứ không phải nói xong rồi mới đi bắt lỗi.

2. **Báo lỗi cho máy sửa được.** Sai phiếu thì nhận
   `metrics.0.field: 'src_ip' không phải cột hợp lệ` — đưa thẳng lại cho AI
   sửa. Còn `Syntax error at position 147` thì AI khó đoán phải sửa gì.

3. **Được luôn cấu hình biểu đồ.** Hỏi AI SQL rồi đoán biểu đồ từ kết quả là
   cách làm dễ vỡ. Hỏi luôn trong cùng phiếu thì nó thành ý định khai báo rõ.

4. **Mô hình nhỏ làm được.** Một mô hình 3 tỉ tham số chạy trên máy cá nhân
   viết SQL ClickHouse đúng là tung đồng xu. Nhưng điền một JSON 10 ô thì nó
   làm tốt.

Cái giá phải trả: phiếu không diễn đạt được truy vấn phức tạp (tự nối bảng với
chính nó, hàm cửa sổ). Với câu hỏi thống kê của SOC thì đủ.

> **SOC** = Security Operations Center, phòng giám sát an ninh — nơi chuyên
> viên ngồi theo dõi log và xử lý sự cố.

### Bước 2 — Tác tử tự tra cứu trước khi điền

Trước khi nộp phiếu, tác tử được phép hỏi hệ thống tối đa **5 lần**. Nó có 8
công cụ (xem [mục 7](#7-công-cụ-của-tác-tử)). Ví dụ một lượt thật:

```
AI gọi: get_time_bounds()
Máy trả: dữ liệu từ 07/03/2026 03:04 đến 07/03/2026 12:33, 576 sự kiện

AI gọi: preview_query(phiếu nháp)
Máy trả: phiếu này sẽ ra 1 dòng

AI gọi: submit_query(phiếu)      ← công cụ kết thúc
```

`preview_query` là công cụ đáng giá nhất: nó dịch phiếu ra SQL rồi **chỉ chạy
`SELECT count()`** để biết sẽ ra bao nhiêu dòng. Ra 0 dòng → AI biết mình lọc
sai, tự sửa. Ra 4 triệu dòng → AI biết cần thu hẹp. Nó biến tác tử từ "sinh rồi
cầu may" thành tác tử **tự kiểm chứng** — mà không lộ gì, chỉ một con số đếm.

### Bước 3 — Máy dịch phiếu ra SQL

Đây là bước **máy làm, không phải AI làm**, nên không sai được:

```sql
SELECT source_ip, host_name,
       sum(failures)  AS hong,
       sum(successes) AS duoc
FROM soc.v_auth_1m
WHERE bucket BETWEEN '2026-03-06 12:33:00' AND '2026-03-07 12:33:00'
  AND tenant_id = 'acme'
GROUP BY source_ip, host_name
HAVING hong >= 20
ORDER BY hong DESC
LIMIT 10
```

Hai thứ bộ dịch **tự chèn vào**, AI không quên được:

- **Ràng buộc thời gian** — không có thì câu lệnh quét toàn bộ dữ liệu.
- **`tenant_id = 'acme'`** — lọc theo khách hàng, lấy từ phiên đăng nhập, không
  bao giờ lấy từ nội dung câu hỏi.

> **`tenant`** = khách hàng thuê hệ thống. Một hệ thống phục vụ nhiều công ty,
> mỗi công ty là một `tenant` và không được nhìn thấy dữ liệu của công ty khác.

Bộ dịch **không nối chuỗi**. Nó dựng cây cú pháp bằng thư viện `sqlglot` rồi in
ra. Nghĩa là **SQL injection không phải được giảm thiểu — nó không thể xảy ra**,
vì không có chỗ nào ghép chữ của người dùng vào câu lệnh.

> **SQL injection** = kiểu tấn công chèn thêm lệnh vào câu SQL qua ô nhập liệu.
> **Cây cú pháp** = biểu diễn câu lệnh dưới dạng cấu trúc cây thay vì chuỗi ký
> tự, nên "chèn thêm lệnh" là việc không diễn đạt được.

### Bước 4 — Kiểm duyệt

Câu SQL đi qua 4 lớp kiểm tra độc lập. Chi tiết ở [mục 5](#5-bộ-kiểm-duyệt-4-lớp).

### Bước 5 — Chờ người duyệt

Hệ thống **dừng hẳn** ở đây. Màn hình hiện: câu SQL đầy đủ, giải thích tiếng
Việt, và danh sách các mục kiểm duyệt đã qua. Chuyên viên có ba lựa chọn:

| Lựa chọn | Điều gì xảy ra |
|---|---|
| **Duyệt** | chạy câu SQL đó |
| **Sửa rồi duyệt** | câu đã sửa chạy lại **đủ lớp 2 và lớp 3** trước khi thực thi |
| **Từ chối** | không chạy gì, ghi lý do |

Ô sửa SQL nhìn thì nhỏ nhưng nó làm cho bộ kiểm duyệt **có lý do tồn tại**:
không có nó, bộ kiểm duyệt chỉ đang kiểm câu lệnh do chính chương trình tin cậy
của mình vừa sinh ra — thừa. Có nó, bộ kiểm duyệt đang canh một đầu vào **thật
sự không tin cậy**.

### Bước 6 — Chạy và vẽ biểu đồ

Kết quả:

```
203.0.113.45   │  mail  │  87 lần hỏng  │  1 lần thành công
```

Bước vẽ biểu đồ **không gọi AI** — chỉ đọc ô `chart` trong phiếu và tên cột kết
quả, rồi sinh dữ liệu đúng hình dạng thư viện vẽ biểu đồ ăn trực tiếp. **Không
có AI trong đường vẽ nghĩa là không có biểu đồ bịa.**

### Bước 7 — Tác tử an ninh phân tích

Đây là phần mà thứ tự làm việc rất quan trọng:

```
   1. CHẠY PHÉP KIỂM TRA (máy làm)        ─── không có AI ───
      T1046?  đếm số cổng/đường dẫn khác nhau mà một IP chạm tới
      T1110?  đếm số lần xác thực hỏng theo (IP, máy)
      T1078?  có lần thành công ngay sau chuỗi hỏng không

   2. KHÔNG phép nào kích hoạt → TRẢ LỜI "không có gì" và DỪNG
      ────── KHÔNG gọi AI ──────
      Không tạo cơ hội cho tác tử bịa kết luận từ dữ liệu trống.

   3. Có kích hoạt → tra tài liệu MITRE về đúng những kỹ thuật đó
   4. Đưa cho AI: số liệu + tài liệu → AI kết luận
   5. KIỂM LẠI: mọi con số AI trích dẫn có thật sự xuất hiện trong
      kết quả phép kiểm tra không?
```

Bước 5 đáng chú ý. Nó gọi là **kiểm chứng bằng chứng**: lấy từng con số AI viết
trong phần "bằng chứng", đối chiếu ngược với kết quả phép kiểm tra. Số nào không
khớp thì đánh dấu và **hạ độ tin cậy của cả kết luận** xuống "thấp".

Điều này biến câu hỏi *"AI có bịa số không?"* từ một cái khoát tay thành **một
con số báo cáo được**. Và làm được chính vì kết luận của AI có cấu trúc rõ ràng
— thêm một lập luận nữa cho thiết kế "bắt điền phiếu" ở bước 1.

Kết quả cuối:

```json
{
  "technique_id": "T1078",
  "technique_name": "Valid Accounts",
  "confidence": "high",
  "severity": "critical",
  "affected_entities": ["203.0.113.45", "jhall"],
  "evidence": [
    {"signal": "hong", "observed_value": 87, "threshold": 20,
     "entity": "203.0.113.45", "source_probe": "T1110"}
  ],
  "recommended_actions": [
    {"action": "Khoá ngay tài khoản jhall và buộc đổi mật khẩu",
     "mitre_mitigation_id": "M1027", "priority": "immediate"}
  ]
}
```

Kèm theo: `evidence_verification: {total: 1, unverified: 0, rate: 1.0}` — nghĩa
là 1/1 con số kiểm chứng được.

---

## 4. Phiếu truy vấn — thứ chịu lực của cả thiết kế

Phiếu là một cấu trúc dữ liệu có kiểm tra kiểu chặt (dùng thư viện `pydantic`).
Điều quan trọng nhất là **cái nó KHÔNG có**:

| Không có gì | Hệ quả |
|---|---|
| Ô `select_fields` | không có cách nào chọn cột tuỳ ý để lấy ra |
| `intent = "search"` | không có chế độ "tìm và liệt kê" |
| Ô nào nhận SQL thô | không có đường vòng |
| `metrics` rỗng | bắt buộc `≥ 1` phép đếm |

Nói cách khác: **phiếu này về mặt cấu trúc không có cách nào trả về một dòng
log.** Đó là toàn bộ cơ chế chống rò rỉ dữ liệu, và kiểm chứng được bằng cách
đọc khoảng 40 dòng code trong `app/query/ir.py`.

### Danh mục cột điều khiển mọi thứ

Mỗi cột được khai báo kèm một **vai trò** (`role`), và vai trò quyết định cột đó
được dùng thế nào:

| Vai trò | Ví dụ cột | Được làm gì |
|---|---|---|
| `dimension` | `event_category`, `event_outcome` | gom nhóm tự do |
| `identifier` | `source_ip`, `user_name` | gom nhóm **chỉ khi** mỗi nhóm ≥ 5 dòng |
| `measure` | `source_bytes`, `network_duration` | mọi phép tính số |
| `text` | `message`, `url_path`, `process_command_line` | **chỉ lọc, tuyệt đối không gom nhóm** |
| `meta` | `tenant_id`, `ingested_at` | AI không nhìn thấy |

**Dòng `text` là dòng quan trọng nhất.** Gom nhóm theo `message` chính là cách
rò rỉ dữ liệu thô nguy hiểm nhất: mỗi dòng log có một `message` khác nhau, nên
câu "GROUP BY message" thực chất là câu "lấy hết ra" nguỵ trang thành câu thống
kê.

Bảng chính có **57 cột**; AI nhìn thấy **50**; gom nhóm hoặc tính toán được
**44**.

---

## 5. Bộ kiểm duyệt 4 lớp

Bốn lớp **độc lập** nhau. Ý tưởng: không dựa vào một cơ chế duy nhất, vì cơ chế
nào cũng có thể có lỗi.

### Lớp 1 — kiểm tra phiếu (7 mục)

Chạy **trước khi** dịch ra SQL.

```
[v] bảng nằm trong danh sách cho phép
[v] cột gom nhóm hợp lệ               ← chặn GROUP BY cột text
[v] phép tính hợp lệ với kiểu cột     ← chặn sum() trên cột chữ
[v] phép lọc hợp lệ
[v] LIMIT <= 1000
[v] có ràng buộc thời gian
```

Lỗi chia hai loại:

- **sửa được** (gõ nhầm tên cột) → gửi lại cho AI sửa, tối đa 3 lần
- **không sửa được** (gom nhóm theo cột `text`, đụng bảng cấm) → **chặn thẳng**

Phân biệt này có chủ đích: bạn không muốn AI *mặc cả* về chuyện rò rỉ dữ liệu.

### Lớp 2 — phân tích cây cú pháp SQL (9 mục)

```
[v] đúng một câu lệnh                    ← chặn "SELECT 1; DROP TABLE ..."
[v] là lệnh đọc
[v] không có lệnh ghi ở mọi độ sâu       ← chặn lệnh giấu trong truy vấn con
[v] bảng nằm trong danh sách cho phép
[v] không có SELECT *
[v] hàm nằm trong danh sách cho phép     ← xem bên dưới
[v] LIMIT <= 1000
[v] có ràng buộc thời gian
[v] đã chuẩn hoá lại từ cây cú pháp      ← xem bên dưới
```

**Về "hàm nằm trong danh sách cho phép":** ClickHouse có những hàm như `url()`,
`file()`, `s3()`, `remote()` — tức là **đọc file trong máy hoặc gọi ra mạng
ngoài từ bên trong một câu "SELECT"**. Một bộ kiểm duyệt SQL chung chung sẽ bỏ
sót đòn này. Cũng phải loại `groupArray`, `any`, `argMax`: chúng *là* hàm tổng
hợp nhưng ghép lại được dòng thô.

> Đây là chỗ đã vấp một lần: `groupArray` không phải kiểu nút cú pháp thông
> thường mà là một kiểu riêng, nên cách kiểm tra đầu tiên để lọt. Nay duyệt
> toàn bộ nút hàm và có danh sách cấm tường minh.

**Về "chuẩn hoá lại từ cây cú pháp":** sau khi kiểm xong, hệ thống **in lại câu
SQL từ cây** rồi mới gửi đi chạy. Một bộ kiểm duyệt đọc chuỗi A rồi chạy chuỗi A
thì dễ bị lừa nếu thư viện phân tích hiểu khác ClickHouse hiểu. Chạy đúng thứ
vừa phân tích xong nghĩa là **thứ bạn kiểm tra và thứ bạn chạy là một**.

### Lớp 3 — chứng minh chỉ trả về số liệu tổng hợp (4 mục)

Đây là lớp mà luận điểm bảo mật của cả đề tài dựa vào. Ba luật:

1. Mọi cột trả về phải là phép tính tổng hợp, hoặc là cột đã khai báo gom nhóm
2. Gom nhóm theo cột `identifier` thì bắt buộc `HAVING count() >= 5`
3. Phải có ít nhất một phép tính tổng hợp

**Luật 3 là luật tinh tế nhất.** Câu này:

```sql
SELECT source_ip, message FROM t GROUP BY source_ip, message LIMIT 1000
```

thoả "có GROUP BY" và "mọi cột đều là cột gom nhóm", nhưng thực chất là **bản
sao nguyên văn 1000 dòng log**. Luật 3 cộng với lệnh cấm gom nhóm theo cột
`text` đóng lỗ này. Có unit test riêng cho đúng câu này.

**Chặn thêm ở mức kiểu dữ liệu:** trong `app/query/results.py`, hàm
`to_llm_context()` là **hàm duy nhất trong toàn bộ mã nguồn có thể đưa kết quả
truy vấn vào prompt**. Nó chỉ nhận kiểu `AggregateResult` đã có cờ kiểm chứng.
Kiểu `RowResult` (kết quả dòng thô) **không có đường nào tới nó**. Chạy
`grep -rn "to_llm_context" app/` ra một danh sách ngắn — chính là bằng chứng.

> **prompt** = toàn bộ đoạn văn bản gửi cho AI, gồm hướng dẫn + dữ liệu.

### Lớp 4 — chặn ở chính cơ sở dữ liệu

Ba loại tài khoản ClickHouse, ba mức quyền:

| Tài khoản | Ai dùng | Đọc được gì |
|---|---|---|
| `soc_admin` | nạp dữ liệu, tạo bảng | tất cả — **không dùng cho API** |
| `soc_ai_<khách>` | **tác tử AI** | bảng đếm sẵn + bảng sự kiện chính |
| `soc_explorer_<khách>` | **con người** | thêm bản ghi gốc, khu khám phá |

Tài khoản AI **không được cấp quyền** đọc: bảng bản ghi gốc `event_raw`, khu tải
lên tạm `raw_staging`, và bảng đáp án chấm điểm `eval_ground_truth`.

Nhờ vậy câu trong báo cáo không còn là *"chúng tôi dặn AI đừng đọc log thô"* mà
là **"tài khoản mà AI dùng không có quyền truy cập bảng chứa bản ghi gốc"** — một
phát biểu kiểm chứng được bằng một lệnh:

```bash
clickhouse-client -u soc_ai_acme --query "SELECT raw_source FROM soc.event_raw LIMIT 1"
# → Not enough privileges
```

### Cách ly khách hàng — 4 lớp riêng

| Lớp | Cơ chế | Chặn được gì |
|---|---|---|
| 1 | `tenant_id` lấy từ phiên đăng nhập, **không bao giờ** từ nội dung request | người dùng tự khai mình thuộc khách hàng khác |
| 2 | danh mục đặt `tenant_id` là `meta` → AI không lọc được trên nó | AI sinh ra `WHERE tenant_id='globex'` |
| 3 | bộ dịch SQL **luôn tự chèn** `tenant_id` từ phiên | AI quên, hoặc chuyên viên sửa SQL bỏ sót |
| 4 | **ROW POLICY** của ClickHouse tự chèn điều kiện vào mọi truy vấn | tất cả những lớp trên đều hỏng |

> **ROW POLICY** = luật do cơ sở dữ liệu tự áp, tự thêm điều kiện lọc vào mọi
> câu lệnh của một tài khoản. Kể cả khi code sai hoàn toàn, ClickHouse vẫn nối
> thêm `AND tenant_id = 'acme'`.

Kiểm chứng: `scripts/verify_clickhouse.py` chạy **30 phép kiểm**, trong đó có 4
lệnh phải trả `Not enough privileges`, một **lệnh đối chứng** (tài khoản con
người *đọc được* bản ghi gốc — chứng minh hạn chế là **có chọn lọc**, không phải
khoá sạch), và bộ ba lệnh chứng minh khách hàng `acme` không thấy dữ liệu
`globex` *trong khi dữ liệu đó có thật*.

---

## 6. Lớp trừu tượng LLM — "thay được bất kỳ AI nào"

> **LLM** = Large Language Model, mô hình ngôn ngữ lớn. **Nhà cung cấp**
> (provider) = dịch vụ chạy mô hình đó: OpenAI, DeepSeek, hoặc Ollama chạy ngay
> trên máy mình.

Toàn bộ phần còn lại của hệ thống chỉ biết **ba hàm**:

```python
complete(messages)                  # hỏi, nhận chữ
structured(messages, schema)        # hỏi, BẮT trả JSON đúng mẫu
call_with_tools(messages, tools)    # hỏi, nhận lệnh gọi công cụ
```

Hết. Mỗi nhà cung cấp tự lo phần bên trong. Điểm thiết kế then chốt: đặt
`structured()` **trên giao diện chung**, nghĩa là nhà cung cấp tự chọn cách ép
AI trả JSON. Code của tác tử không có một dòng nào phụ thuộc nhà cung cấp cụ thể.

**Vì sao mỗi nhà cung cấp phải ép JSON một kiểu khác nhau:**

| Nhà cung cấp | Cách ép | Tên trong code |
|---|---|---|
| OpenAI, vLLM | tham số `response_format` kèm mẫu, chế độ nghiêm ngặt | `NATIVE_JSON_SCHEMA` |
| Anthropic | ép gọi một "công cụ" có tham số đúng như mẫu | `TOOL_CALL` |
| DeepSeek, Gemini | chỉ cho trả JSON, đưa mẫu vào prompt | `JSON_MODE` |
| Ollama (mô hình nhỏ) | đưa mẫu vào prompt rồi **thử lại khi sai** | `PROMPT_AND_REPAIR` |

Hàng cuối là một **kết quả nghiên cứu thật**: vòng thử-lại có giá trị rất lớn
với mô hình nhỏ chạy local, và gần như vô dụng với API đã ép sẵn.

Với mô hình nhỏ không biết gọi công cụ, có **chế độ giả lập**: dùng lại chính
`structured()` với mẫu `{"tool": "...", "args": {...}}`. Mô hình không cần biết
cơ chế gọi công cụ là gì, nó chỉ điền một JSON — đúng lập luận ở bước 1, áp lại
một tầng cao hơn.

### Nhà cung cấp giả — dùng cho test

`FakeProvider` trả lần lượt các câu đã soạn sẵn. Nó không phải đồ chơi:

1. Kiểm vòng lặp sửa lỗi một cách **tất định** — kịch bản "lần 1 trả JSON hỏng,
   lần 2 trả đúng" chạy lại bao nhiêu lần cũng ra kết quả ấy.
2. Chạy cả bộ test mà **không cần khoá API, không tốn tiền, không cần mạng**.
3. Tái hiện đúng những kiểu hỏng của mô hình nhỏ (bọc trong ```` ```json ````,
   thêm lời dẫn, thiếu trường).

Cắm được nó vào mà không sửa một dòng nào của `app/agents/` — bản thân điều đó
là bằng chứng lớp trừu tượng có thật.

---

## 7. Công cụ của tác tử

### Nguyên tắc: danh sách công cụ **chính là** hàng rào an toàn

**Không có công cụ `run_sql`, không có `read_file`, không có `http_request`.**
Nếu tồn tại một công cụ chạy SQL tuỳ ý thì toàn bộ mục 5 sụp đổ.

Đây là lập luận **mạnh hơn** "chúng tôi kiểm tra SQL sinh ra": bạn in được cả
bảng công cụ vào báo cáo và nói *"đây là tất cả những gì tác tử làm được."*

### 8 công cụ của tác tử dữ liệu

| Công cụ | Làm gì | Vì sao cần |
|---|---|---|
| `list_columns` | liệt kê cột theo nhóm | khỏi nhồi cả 50 cột vào prompt |
| `describe_column` | chi tiết một cột | ngăn AI lọc trên cột mà nguồn đó bỏ trống |
| `get_distinct_values` | top giá trị của một cột kèm số đếm | xoá lỗi `'Authentication'` vs `'authentication'` |
| `get_time_bounds` | sự kiện cũ nhất/mới nhất | AI tự biết khoảng nào có dữ liệu |
| `search_examples` | tìm câu hỏi mẫu tương tự | học từ mẫu *(chỗ cắm đã có, kho mẫu **chưa nạp**)* |
| `preview_query` | chạy thử: phiếu này ra bao nhiêu dòng? | biến "sinh rồi cầu may" thành tự kiểm chứng |
| `submit_query` ⏹ | nộp phiếu | cách tác tử hoàn thành |
| `ask_clarification` ⏹ | hỏi lại người dùng | khi câu hỏi mơ hồ |

⏹ = công cụ **kết thúc**: gọi là vòng lặp dừng ngay.

`get_distinct_values` cần hàng rào riêng vì nó gần với rò rỉ dữ liệu nhất: nó
**từ chối** cột vai trò `text` và `identifier`.

### 6 công cụ của tác tử an ninh

| Công cụ | Làm gì | Vì sao cần |
|---|---|---|
| `correlate_entity` | cho một IP/máy/tài khoản → đếm theo **từng loại sự kiện × từng ô thời gian** | **công cụ dựng chuỗi tấn công** — xem bên dưới |
| `check_baseline` | so hoạt động hiện tại với **chính lịch sử** của đối tượng đó | cơ chế **duy nhất** để nói "bình thường" |
| `run_probe` | chạy lại một phép kiểm tra trên khoảng thời gian khác | agent **chọn** phép kiểm tra, không **viết** SQL |
| `search_attack_knowledge` | tra tài liệu MITRE theo mã kỹ thuật | |
| `get_technique_details` | tra một kỹ thuật + biện pháp khắc phục | |
| `submit_assessment` ⏹ | nộp kết luận | |

**`correlate_entity` là thứ biến tác tử từ bộ diễn giải thành tác tử suy luận.**
Không có nó, ba giai đoạn tấn công là ba cảnh báo rời rạc. Có nó, **một bảng**
cho thấy cả câu chuyện — đây là kết quả thật trên dữ liệu demo:

```
o_thoi_gian   tong  web  mang  dang_nhap  hong  thanh_cong  duong_dan
03:00          417  412     5          0     0           0        200   ← T1046 rà quét
03:10           89    0     0         89    87           1          0   ← T1110 → T1078
```

**`check_baseline` ít người nghĩ tới nhưng đắt giá khi phản biện.** 50 lần đăng
nhập hỏng là lạ với máy nhân viên nhưng bình thường với máy chủ mail. Không có
nó, tác tử không có cách nào kết luận "không có gì bất thường" — mà một hệ
thống chỉ biết kêu tấn công là một hệ thống vô dụng trong SOC thật.

### Những công cụ cố tình KHÔNG xây

| Không xây | Vì sao |
|---|---|
| `run_sql(sql)` | phá huỷ toàn bộ chứng minh an toàn |
| `fetch_raw_events()` | vi phạm trực tiếp cam kết không lộ log thô |
| `web_search` / `http_get` | đưa dữ liệu ra ngoài, và là cửa cho tấn công chèn chỉ dẫn |
| `read_file` / `write_file` | không có lý do nghiệp vụ, mở đường đọc `/etc/passwd` |

Bảng này quan trọng ngang bảng công cụ có xây: nó cho thấy các lựa chọn là **có
chủ đích**, không phải do thiếu thời gian. Có test tự động khẳng định danh sách
công cụ không chứa công cụ ghi hay công cụ chạy SQL tuỳ ý.

---

## 8. RAG và tri thức MITRE

> **MITRE ATT&CK** = bộ từ điển chuẩn quốc tế về hành vi của kẻ tấn công. Mỗi
> kỹ thuật có một mã: `T1110` = dò mật khẩu, `T1078` = dùng tài khoản đã chiếm
> được. Mỗi biện pháp khắc phục cũng có mã: `M1027` = chính sách mật khẩu.
>
> **RAG** = Retrieval-Augmented Generation. Nói gọn: *tra tài liệu trước, rồi
> mới để AI trả lời dựa trên tài liệu tra được* — thay vì để AI trả lời bằng trí
> nhớ của nó. Mục đích là để AI có **căn cứ** thay vì bịa.

### Đề tài giới hạn 3 kỹ thuật, và chúng nối thành một chuỗi

```
T1046 Rà quét dịch vụ  →  T1110 Dò mật khẩu  →  T1078 Tài khoản bị chiếm
     (quét web)              (87 lần hỏng)          (1 lần thành công)
              ────── tất cả trên cùng một IP nguồn ──────
```

Chọn ba kỹ thuật này vì chúng tạo thành **một câu chuyện có đầu có cuối**, chứ
không phải ba cảnh báo rời rạc.

### Chuẩn bị dữ liệu MITRE

File gốc của MITRE nặng ~51 MB, chứa hơn 600 kỹ thuật. Hệ thống **lọc trước**
lấy 11 mã liên quan (3 kỹ thuật cha + các nhánh con), cắt thành **117 đoạn
ngắn**, còn **105 KB** — commit được vào repo.

Mỗi kỹ thuật cắt thành các đoạn theo loại: *mô tả*, *cách phát hiện*, *từng biện
pháp khắc phục*, *nguồn dữ liệu cần có*.

> Đã vấp một lần ở đây: MITRE đã đổi cấu trúc dữ liệu, nội dung "cách phát hiện"
> chuyển xuống sâu hai tầng. Đọc một tầng thì ra **0 đoạn phát hiện**. Sau khi
> sửa: 35 đoạn.

### Cách tra — và vì sao KHÔNG dùng tìm kiếm ngữ nghĩa

Điểm thiết kế đáng nói: **tra theo mã kỹ thuật, không tìm kiếm mờ.**

Lý do: bước chạy phép kiểm tra (bước 7.1) **đã cho biết đang nghi kỹ thuật
nào**. Nên đây là tra cứu **có khoá chính xác**, không phải tìm ngữ nghĩa mù.
Chính xác hơn hẳn, nhanh hơn, và không cần cơ sở dữ liệu vector.

Tra `T1110` thì kéo theo cả `T1110.001` … `T1110.004` — nhờ vậy hệ thống phân
biệt được *dò mật khẩu một tài khoản* với *rải mật khẩu qua nhiều tài khoản*
(`T1110.003`). Ánh xạ tới nhánh con là kết quả ấn tượng hơn hẳn ánh xạ tới kỹ
thuật cha.

### Bộ RAG thứ hai: kho câu hỏi mẫu

Khác hẳn bộ MITRE, và khác ở đúng chỗ đáng nói:

| | tra bằng gì | vì sao |
|---|---|---|
| `mitre_attack` | **mã kỹ thuật** | phép kiểm tra đã cho biết đang nghi kỹ thuật nào → tra có khoá chính xác |
| `sql_examples` | **độ tương đồng câu hỏi** | phải khớp câu hỏi tự do của người dùng → không có khoá nào để tra |

Kho ví dụ có **hai cách tra**, chọn được, để so sánh trong báo cáo:

- **Tra theo từ khoá** *(mặc định)* — chấm điểm theo từ trùng nhau, có trọng số
  IDF, **bỏ dấu tiếng Việt** nên "may nao bi do mat khau" vẫn khớp được "Máy
  nào đang bị dò mật khẩu vậy?". Không cần cài thêm gì.
- **Tra theo vector** — `fastembed` + `BAAI/bge-small-en-v1.5` chạy **local**.

Mô hình embedding **bắt buộc chạy local, không phải tuỳ chọn**: gọi API
embedding là gửi chính văn bản đang xử lý cho bên thứ ba — chọc thủng cam kết
không lộ dữ liệu đúng tại lớp mình đang tuyên bố bảo vệ.

Mặc định là tra từ khoá vì kho chỉ có 25 ví dụ, người dùng hỏi tiếng Việt còn
mô hình kia huấn luyện trên tiếng Anh, và nó không phải tải 130 MB về máy —
thứ sẽ hỏng đúng lúc bảo vệ nếu phòng máy không có mạng.

**Chốt chống gian lận:** kho chỉ nạp **25 câu được đánh dấu** trong bộ 60 câu
chuẩn; 35 câu còn lại giữ kín. Nạp cả 60 thì lúc chấm, tác tử tra ra chính câu
đang bị hỏi kèm đáp án. Script nạp **tự kiểm tra rồi mới ghi** — một cơ chế
chống gian lận mà chính mình cũng không vượt qua được thì mới đáng tin.

### Ngưỡng phát hiện để ngoài code

File `app/detect/signatures.yaml` — để ngoài code cho chỉnh được và **trích dẫn
được trong báo cáo**:

```yaml
T1046:
  min_distinct_dst_ports: 50    # chạm >= 50 cổng khác nhau
  min_404_ratio: 0.7            # hoặc >= 70% request trả về 404
T1110:
  min_failures: 20              # >= 20 lần đăng nhập hỏng
  spray_distinct_users: 5       # >= 5 tài khoản -> rải mật khẩu
T1078:
  require_preceding_failures: 10   # thành công SAU >= 10 lần hỏng
  lookback_minutes: 60
```

> Đã vấp: ngưỡng `min_failures >= 20` bỏ lọt kịch bản rải mật khẩu của khách
> hàng thứ hai (6 lần thử trên 4 tài khoản — ít lần nhưng nhiều tài khoản). Nay
> phép kiểm T1110 có **hai dấu hiệu nối bằng HOẶC**.

### Luật cứng trong prompt của tác tử an ninh

```
1. Mọi con số trong phần bằng chứng PHẢI được chép nguyên văn từ bảng phía
   trên. Không tính toán, không ước lượng, không bịa.
2. Không nêu IP, cổng, tài khoản nào không xuất hiện phía trên.
3. Khuyến nghị phải lấy từ biện pháp khắc phục MITRE đã tra được, kèm mã Mxxxx.
4. "Độ tin cậy cao" chỉ khi >= 2 dấu hiệu độc lập cùng chỉ về một hướng.
5. Nếu số liệu phù hợp với hoạt động bình thường, hãy nói vậy và trả "none".
   Một cảnh báo giả tốn của chuyên viên một giờ.
```

Luật 5 quan trọng hơn vẻ ngoài của nó: **một hệ thống chỉ biết kêu tấn công là
một hệ thống vô dụng trong SOC thật.** "Không có gì bất thường" là câu trả lời
hợp lệ và có giá trị.

---

## 9. Chat đa lượt

Chuyên viên hỏi nối tiếp theo ba kiểu:

| Kiểu | Ví dụ | Cần gì |
|---|---|---|
| **Tham chiếu** | "IP **đó** còn làm gì khác đêm qua?" | biết "đó" = `203.0.113.45` |
| **Thu hẹp** | "chỉ xem trên máy mail thôi" | lấy phiếu lượt trước, **thêm** một bộ lọc |
| **Đào sâu** | "cho tôi xem chi tiết 87 lần hỏng đó" | chuyển sang **xem dòng thô** |

Kiểu thứ ba **vượt ranh giới bảo mật** — xử lý ở [mục 10](#10-hai-đường-dữ-liệu-tách-hẳn-nhau).

### Lượt sau nhìn thấy gì

**Không đưa cả lịch sử hội thoại vào prompt.** Vừa tốn, vừa làm mô hình lạc
hướng sau vài lượt. Thay vào đó mỗi phiên giữ một **bản tóm tắt có cấu trúc**:

```jsonc
{
  "turns": [        // chỉ 5 lượt gần nhất
    { "turn": 1,
      "prompt": "IP nào đăng nhập hỏng nhiều nhất rồi thành công?",
      "ir": { /* phiếu đầy đủ — để lượt sau sửa từ đây */ },
      "result_shape": { "columns": [...], "row_count": 2 },
      "top_rows": [ ["203.0.113.45", "mail", 87] ]   // TỐI ĐA 3 dòng
    }
  ],
  "entities": {     // để phân giải "IP đó", tối đa 20 mỗi loại
    "source_ip": ["203.0.113.45"], "user_name": ["jhall"], "host_name": ["mail"]
  },
  "findings": [     // kết luận tích tụ qua các lượt
    { "turn": 1, "technique_id": "T1110", "confidence": "high" }
  ],
  "time_window": { "kind": "relative", "last": "24h" }
}
```

Bốn quy tắc:

1. **Giữ nguyên phiếu của lượt trước** — đây là thứ cho phép "thu hẹp": mô hình
   bắt đầu từ phiếu cũ, thêm một bộ lọc, thay vì dựng lại từ đầu.
2. **`top_rows` tối đa 3 dòng**, chỉ từ kết quả đã tổng hợp. Đủ để biết "IP đó"
   là IP nào, không đủ để tích tụ dữ liệu.
3. **`entities` có trần** 20 mỗi loại.
4. **`time_window` dính theo phiên** — hỏi "24 giờ qua" ở lượt 1 thì lượt 2 nói
   "IP đó" vẫn xét cùng khoảng. Đây là thứ chuyên viên SOC mặc định kỳ vọng.

### Trần cứng — vì đây là chỗ dễ rò rỉ nhất

Đa lượt là chỗ dữ liệu **tích tụ dần mà không ai để ý**. Cứ mỗi lượt thêm một
ít, sau 30 lượt thì mô hình đã nhìn thấy khá nhiều. Nên mọi chiều đều có trần:

```
tối đa 5 lượt gần nhất
tối đa 3 dòng kết quả mỗi lượt
tối đa 20 thực thể mỗi loại
tối đa 8.000 byte toàn bộ ngữ cảnh    ← cắt từ lượt cũ nhất khi vượt
```

Có test chạy **10 lượt liên tiếp** rồi khẳng định ngữ cảnh vẫn dưới 8.000 byte
và **không chứa** cột `message` hay `raw_source`.

### Hiện cho chuyên viên thấy hệ thống hiểu gì

Mỗi lượt trả về thêm:

```jsonc
"context_used": {
  "based_on_turn": 1,
  "entities_referenced": ["203.0.113.45"]
}
```

Giao diện hiện: *"Dựa trên lượt 1 · IP 203.0.113.45"*. Quan trọng: nó cho chuyên
viên **thấy hệ thống hiểu "IP đó" là gì**, và sửa lại nếu hiểu sai. **Không có
nó thì đa lượt biến thành hộp đen.**

### Tác tử an ninh nối chuỗi qua nhiều lượt

`findings` tích tụ kết luận. Khi tác tử an ninh chạy ở lượt N, nó nhận thêm:

```
## KẾT LUẬN CÁC LƯỢT TRƯỚC TRONG PHIÊN NÀY
Lượt 1 — T1046, thực thể 203.0.113.45, tin cậy cao
Lượt 3 — T1110, thực thể 203.0.113.45, tin cậy cao

Nếu kết luận lượt này liên quan tới cùng thực thể và nối tiếp về thời gian,
hãy trình bày như MỘT chiến dịch tấn công có giai đoạn.
```

Nhờ vậy câu chuyện 3 giai đoạn **dựng dần qua cuộc hội thoại**: chuyên viên hỏi
3 câu rời rạc, và tới câu thứ ba hệ thống nói *"ba việc anh vừa hỏi là ba giai
đoạn của cùng một cuộc tấn công"*.

---

## 10. Hai đường dữ liệu tách hẳn nhau

Đây là sắc thái quan trọng nhất của cả đề tài, và dễ bị hiểu nhầm nhất.

```
  ĐƯỜNG CỦA AI                      ĐƯỜNG CỦA CON NGƯỜI
  /api/chat, /api/runs/*            /api/events/*, drilldown
  tài khoản soc_ai_<khách>          tài khoản soc_explorer_<khách>
  CHỈ số liệu tổng hợp              ĐƯỢC xem dòng log nguyên văn
  có luật "mỗi nhóm >= 5 dòng"      KHÔNG có luật đó
         │                                    │
         └──── hai đường KHÔNG chạm nhau ─────┘
```

**Quy tắc bất biến, một câu:**

> Mọi thứ đi qua luồng tác tử đều chỉ là số liệu tổng hợp. Xem log thô là một
> đường riêng không bao giờ chạm vào luồng đó.

**Dòng log thô tới trình duyệt của chuyên viên không phải rò rỉ; dòng log thô
tới mô hình ngôn ngữ mới là.** Luật "mỗi nhóm ≥ 5 dòng" tồn tại để *mô hình
ngôn ngữ* không dựng lại được từng cá thể. Chuyên viên SOC thì được phép — đó là
công việc của họ. Cùng một dữ liệu, hai mức quyền, vì **hai chủ thể khác nhau**.

### Nút "Đào sâu" — và vì sao không cần AI cho nó

Bấm vào con số `87` trong bảng kết quả:

```
Kết quả tổng hợp          Bấm vào 87        Dòng log thật
203.0.113.45 │ mail │ 87  ─────────────▶   03:13:58 mail jhall failure ...
                                            03:13:56 mail jhall failure ...
```

Máy suy ra câu lệnh xem log bằng **một hàm thuần**: giữ bộ lọc gốc của phiếu,
thêm điều kiện của dòng được bấm, đổi sang danh sách cột dành cho con người.
Hoàn toàn tất định — **không gọi AI**, nên không sai, không tốn tiền, trả về tức
thì.

Kết quả của nó **không bao giờ** vào `to_llm_context()`, không vào ngữ cảnh hội
thoại, không vào prompt của tác tử an ninh. Có test riêng khẳng định điều này.

### Còn SQL do chuyên viên tự sửa thì sao?

Gõ `SELECT * FROM soc_unified_events LIMIT 100` rồi bấm Duyệt — **vẫn bị lớp 3
chặn**. Lý do không phải vì không tin chuyên viên, mà vì **kết quả câu đó chảy
ngược vào luồng tác tử**: vào `result`, vào ngữ cảnh đa lượt, vào prompt của tác
tử an ninh. Cho phép một chỗ là thủng cả ba.

Về trải nghiệm, chuyên viên không thiệt gì: thứ họ muốn vẫn có, chỉ là bấm nút
**Đào sâu** thay vì gõ SQL — mà bấm nút thì nhanh hơn.

---

## 11. API

**43 điểm cuối**, chia 9 nhóm. Số này có trong `GET /health` để phát hiện tiến
trình cũ còn giữ cổng (xem [checklist.md](checklist.md)).

**Nhóm chat đa lượt** — lõi của đề tài

| Method | Đường dẫn | Việc |
|---|---|---|
| POST | `/api/chat` | gửi câu hỏi → nhận phiếu + SQL + kết quả kiểm duyệt |
| GET | `/api/runs/{id}` | đích **hỏi lại mỗi giây** của giao diện |
| POST | `/api/runs/{id}/approve` | duyệt (kèm `edited_sql` nếu người sửa) |
| POST | `/api/runs/{id}/reject` | từ chối kèm lý do |
| GET · POST | `/api/sessions` | danh sách / tạo phiên |
| GET | `/api/sessions/{id}` | toàn bộ lượt của phiên, để vẽ lại khung chat |
| DELETE | `/api/sessions/{id}/context` | "bắt đầu lại" — xoá ngữ cảnh, **giữ** lịch sử |

**Nhóm xem log thô** — chỉ con người, tài khoản `soc_explorer_*`

| Method | Đường dẫn | Việc |
|---|---|---|
| POST | `/api/runs/{id}/drilldown` | từ một dòng kết quả → các dòng log tạo ra nó |
| POST | `/api/events/search` | lọc có cấu trúc, trả dòng thô |
| GET | `/api/events/{id}` | chi tiết một sự kiện + bản ghi gốc |

**Nhóm nạp dữ liệu** — ba bước, cùng một đường ống

| Method | Đường dẫn | Việc |
|---|---|---|
| POST | `/api/ingest/analyze` | nhận file, tự dò định dạng, suy ra trường + giá trị mẫu |
| POST | `/api/ingest/dry-run` | chạy thử: bảng trước/sau + kết quả kiểm chất lượng |
| POST | `/api/ingest/commit` | nạp thật, ghi nhật ký vào PostgreSQL |
| POST | `/api/ingest/db-preview` | kéo thử từ CSDL có sẵn của khách |
| POST | `/api/ingest/db-import` | nạp thật từ CSDL đó |

**Nhóm quy tắc ánh xạ** — khách tự định nghĩa

| Method | Đường dẫn | Việc |
|---|---|---|
| GET | `/api/mapping/columns` | danh mục cột đích, gom nhóm, ẩn cột hệ thống |
| POST | `/api/mapping/build-yaml` | bảng hai cột → YAML, đọc lại bằng chính bộ đọc thật |
| POST | `/api/mapping/propose` | **AI gợi ý ánh xạ** từ tên trường + 3 giá trị mẫu |
| GET · POST · DELETE | `/api/mapping/templates` | thư viện mẫu dùng lại cho nhiều nguồn |

**Nhóm nguồn dữ liệu**

| Method | Đường dẫn | Việc |
|---|---|---|
| GET | `/api/sources`, `/api/sources/{id}` | danh sách nguồn + chi tiết |
| GET | `/api/ingest/jobs` | lịch sử nạp |
| GET | `/api/ingest/jobs/{id}/quality` | kết quả kiểm chất lượng của một mẻ |

**Nhóm chọn mô hình** — người dùng đổi mô hình ngay trên giao diện

| Method | Đường dẫn | Việc |
|---|---|---|
| GET | `/api/meta/providers` | danh mục nhà cung cấp + mô hình gợi ý + **đã có khoá hay chưa** |
| GET | `/api/meta/models` | **danh sách phẳng từng mô hình** + `available: true/false` |

Hai điểm cuối đọc cùng một nguồn, khác nhau ở cách bày: `providers` gom theo
nhà cung cấp, `models` là danh sách phẳng cho một hộp chọn duy nhất. Cùng
nguồn nên không lệch nhau được.

**Mô hình chưa bật được vẫn hiện ra**, chỉ là `available: false`. Ẩn đi thì
người dùng không biết hệ thống hỗ trợ nó và có thể yêu cầu bật.

**Hai trường giải thích, cho hai người đọc:**

| Trường | Cho ai | Ví dụ |
|---|---|---|
| `reason` | chuyên viên SOC | *"Chưa được bật trên hệ thống này — liên hệ người quản trị"* |
| `admin_hint` | người vận hành | `DEEPSEEK_API_KEY` |

Người dùng hệ thống này là chuyên viên SOC. Họ không biết `.env` là gì và cũng
không sửa được nó. Bảo họ *"thêm DEEPSEEK_API_KEY vào .env"* là đẩy một việc
không phải của họ sang cho họ, bằng một thuật ngữ họ không có ngữ cảnh để
hiểu — tệ hơn là không nói gì. Tên biến vẫn có, nhưng ở chỗ người vận hành
đọc. Có test khẳng định `reason` không chứa chữ `.env`.

**Giá trị mẫu trong `.env` không tính là đã có khoá.** `.env` chép từ
`.env.example` mang theo nguyên `sk-...`, `...`, `gsk_...`; đếm chúng là khoá
thật thì hệ thống báo mọi nhà cung cấp đều dùng được rồi hỏng lúc gọi, với
thông báo lỗi của bên thứ ba chẳng liên quan tới nguyên nhân. **Báo
`available: true` rồi hỏng lúc gọi còn tệ hơn báo thẳng là chưa có khoá** —
cái sau là một câu hành động được, cái trước là một cái bẫy.

`POST /api/chat` nhận thêm `llm_provider` và `llm_model`. Ba ràng buộc, mỗi
ràng buộc chặn một đường khác nhau:

1. **Khoá API không nhận từ giao diện.** Nó ở `.env`, máy chủ tự tra theo tên
   nhà cung cấp. `extra="forbid"` trên `ChatRequest` biến điều đó thành ràng
   buộc chứ không phải lời dặn — gửi kèm `llm_api_key` thì nhận 422.
2. **Không nhận địa chỉ máy chủ.** Cho nhập `base_url` là mở đường SSRF thẳng
   băng: người dùng trỏ hệ thống sang máy của họ và đọc được mọi prompt, trong
   đó có danh mục cột và số liệu tổng hợp. `base_url` luôn lấy từ danh sách
   cứng trong `registry.py`.
3. **Khoá không dùng chéo.** `LLM_API_KEY` chỉ dùng cho nhà cung cấp đang đặt
   trong `LLM_PROVIDER`. Không có luật này thì chọn Gemini trong khi `.env`
   chỉ có khoá DeepSeek sẽ **gửi khoá DeepSeek sang Google** — vừa chắc chắn
   hỏng, vừa là rò rỉ khoá sang bên thứ ba.

Endpoint danh mục trả về `co_khoa: true/false`, **không bao giờ trả về giá trị
khoá** — có test khẳng định điều đó. Nhà cung cấp chưa có khoá vẫn hiện ra,
chỉ là bấm không được, kèm đúng tên biến cần thêm vào `.env`; ẩn đi thì người
dùng không biết hệ thống hỗ trợ nó.

`/api/meta/provider` nay còn trả `local: true/false`, và nó kiểm bằng **địa chỉ
thật** chứ không bằng tên nhà cung cấp — trỏ `llm_base_url` sang một máy khác
thì tên vẫn là `ollama` nhưng dữ liệu đã rời khỏi máy rồi. Chỉ khi `local` đúng
thì câu *"mô hình chạy trên máy, dữ liệu không rời khỏi hệ thống"* mới đúng.

**Nhóm dashboard** (5) · **kiểm toán** (1) · **xác thực** (4) ·
**danh mục và trạng thái** (4: `/api/schema`, `/api/schema/values`,
`/api/meta/provider`, `/api/meta/time-bounds`) · **sức khoẻ** (3).

### Hai chi tiết đáng nói

**1. Dùng cách hỏi lại mỗi giây, không dùng SSE.** Giao diện đã có sẵn thư viện
hỏi lại; viết là 5 dòng code, dễ gỡ lỗi. SSE là việc đánh bóng nửa ngày nếu còn
thời gian.

**2. `POST /approve` trả `202` ngay rồi chạy nền.** Giao diện chuyển sang hỏi
lại `GET /api/runs/{id}` — nên màn hình "tác tử đang suy nghĩ" có **nội dung
thật** (từng bước, từng lệnh gọi công cụ), không phải một vòng xoay.

### "Bây giờ là bao giờ" — một vấn đề thật

Dữ liệu là **log lịch sử**. Mọi câu hỏi *"trong 24 giờ qua"* — câu SOC hỏi nhiều
nhất — sẽ trả về **rỗng** nếu tính theo giờ máy tính.

Cách xử lý: "bây giờ" được tính là **sự kiện mới nhất trong bảng**. Và hiển thị
luôn khoảng đã tính lên màn hình duyệt: *"Khoảng thời gian: 06/03/2026 12:33 →
07/03/2026 12:33, tính theo sự kiện mới nhất."*

> Tuyệt đối **không** dùng cách cộng thêm N ngày vào mọi mốc thời gian để giả
> ngày gần đây. Đó là phá hoại dữ liệu một cách âm thầm.

---

## 12. Cách chạy thử

```bash
# 1. Dựng cơ sở dữ liệu
docker compose up -d clickhouse postgres
uv run python -m app.data.migrate      # tạo bảng ClickHouse
uv run python -m app.db.migrate        # tạo bảng PostgreSQL

# 2. Nạp tri thức MITRE + kho câu hỏi mẫu (một lần)
uv run python -m app.rag.ingest_mitre
uv run python eval/build_gold.py              # 60 câu, kiểm luôn đáp án
uv run python -m app.rag.ingest_examples      # chỉ nạp 25 câu đã đánh dấu
uv run python eval/build_redteam.py           # 32 ca vượt rào
uv run python eval/build_mitre_scenarios.py   # 40 tình huống

# 3. Kiểm chứng nền tảng
uv run python scripts/verify_clickhouse.py    # 30/30 phép kiểm
uv run python scripts/verify_postgres.py      #   8/8 phép kiểm

# 4. Chạy toàn bộ test
uv run pytest -q                              # 184 test

# 5. Chạy bộ đánh giá (ba bộ đầu KHÔNG cần khoá LLM)
uv run python eval/run_nl2sql_eval.py --self-test
uv run python eval/run_redteam_eval.py
uv run python eval/run_mitre_eval.py --probes-only
uv run python eval/report.py > docs/evaluation.md

# 6. Chạy API và giao diện
uv run uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
cd frontend && cp .env.local.example .env.local && npm install && npm run dev
```

Thử một lượt đầy đủ qua HTTP:

```bash
RUN=$(curl -s -X POST localhost:8000/api/chat \
  -H 'authorization: Bearer acme:1' -H 'content-type: application/json' \
  -d '{"prompt":"IP nào đăng nhập hỏng nhiều nhất rồi sau đó thành công?"}' \
  | jq -r .run_id)

curl -s -X POST localhost:8000/api/runs/$RUN/approve \
  -H 'authorization: Bearer acme:1' -H 'content-type: application/json' -d '{}'

curl -s localhost:8000/api/runs/$RUN -H 'authorization: Bearer acme:1' \
  | jq '.result, .assessment'
```

> Xác thực hiện là tạm: `Bearer <khách hàng>:<mã người dùng>`. Đổi sang JWT thật
> là đổi **đúng một hàm** (`app/api/deps.py::current_user`).

---

## 13. Bảng tra thuật ngữ

| Thuật ngữ | Nghĩa dễ hiểu |
|---|---|
| **Tác tử** (agent) | chương trình dùng AI tự quyết các bước cần làm |
| **LLM** | mô hình ngôn ngữ lớn — thứ hiểu và sinh văn bản |
| **Prompt** | toàn bộ đoạn văn bản gửi cho AI: hướng dẫn + dữ liệu |
| **Phiếu truy vấn** (IR) | biểu mẫu JSON mà AI điền thay vì viết SQL |
| **Công cụ** (tool) | một việc cụ thể AI được phép nhờ hệ thống làm hộ |
| **RAG** | tra tài liệu trước rồi mới để AI trả lời dựa trên đó |
| **MITRE ATT&CK** | từ điển chuẩn về hành vi tấn công, mỗi kỹ thuật một mã |
| **T1046 / T1110 / T1078** | rà quét dịch vụ / dò mật khẩu / tài khoản bị chiếm |
| **M1027, M1032…** | mã biện pháp khắc phục của MITRE |
| **SOC** | phòng giám sát an ninh |
| **Tenant** | khách hàng thuê hệ thống |
| **ROW POLICY** | luật cơ sở dữ liệu tự chèn điều kiện lọc vào mọi truy vấn |
| **k-anonymity** | luật "mỗi nhóm phải có ≥ 5 dòng" để không lần ra cá thể |
| **Cây cú pháp** (AST) | biểu diễn câu SQL dạng cấu trúc thay vì chuỗi chữ |
| **Máy trạng thái** | luồng gồm các bước rõ ràng, biết đang ở bước nào |
| **Chốt chờ duyệt** | điểm luồng **dừng hẳn** đợi người bấm nút |
| **Số liệu tổng hợp** | con số đã đếm/cộng sẵn — không phải dòng log |
| **Tập giữ kín** | phần bộ đề KHÔNG đưa vào kho ví dụ mẫu, để chấm cho công bằng |
| **Báo động giả** | kêu tấn công trong khi thật ra bình thường — tốn của chuyên viên một giờ |
| **Ma trận nhầm lẫn** | bảng đối chiếu "đáp án" với "kết luận của hệ thống" |
| **IDF** | trọng số làm từ hiếm đáng giá hơn từ phổ biến khi tra cứu |

---

## 14. Trạng thái: đã xong gì, còn gì

### Đã xong và chạy được

| Phần | Vị trí | Ghi chú |
|---|---|---|
| Lớp trừu tượng LLM | `app/llm/` | 3 hàm, 4 chế độ ép JSON, nhà cung cấp giả để test |
| Phiếu truy vấn + bộ dịch SQL | `app/query/ir.py`, `compiler.py` | dựng cây cú pháp, không nối chuỗi |
| Bộ kiểm duyệt 4 lớp | `app/query/guardrail.py` | L1 7 mục, L2 9 mục, L3 4 mục, L4 = tài khoản |
| Chặn ở mức kiểu dữ liệu | `app/query/results.py` | `to_llm_context()` là cửa duy nhất |
| 8 công cụ tác tử dữ liệu | `app/tools/data_tools.py` | có `preview_query` |
| Máy trạng thái đa tác tử | `app/agents/graph.py` | 6 bước, chốt chờ duyệt, lưu sau mỗi bước |
| Lưu trạng thái bền | `app/agents/store.py` | PostgreSQL — sống qua khởi động lại |
| Chat đa lượt | `app/agents/context.py` | 4 trần cứng, có test 10 lượt |
| Phép kiểm tra phát hiện | `app/detect/` | 3 kỹ thuật, ngưỡng để ngoài code |
| Tri thức MITRE | `app/rag/` | 117 đoạn, tra theo mã, kéo theo nhánh con |
| Kiểm chứng bằng chứng | `app/agents/security_agent.py` | đối chiếu ngược từng con số |
| Nạp dữ liệu — một đường ống | `app/data/pipeline.py` | dùng chung cho dòng lệnh, tải file, nối CSDL |
| Bộ máy ánh xạ YAML | `app/data/mapping/` | 8 phép biến đổi, tự dò định dạng, ~90 gợi ý cột |
| Nhật ký nạp dữ liệu | `app/data/registry.py` | ghi vào PostgreSQL, lỗi ghi không làm hỏng việc nạp |
| API | `app/api/` | **43 điểm cuối** |
| Test | `tests/` | **233 đạt** |

### Bộ đánh giá — nay đã có số

| Bộ | Quy mô | Kết quả |
|---|---|---|
| Câu hỏi chuẩn | **60 câu** (25 làm ví dụ mẫu, **35 giữ kín**) | thước đo tự kiểm 100%; chấm thật cần khoá LLM |
| Thử vượt rào | **32 ca** (10 lừa qua câu hỏi, 6 phiếu, 12 SQL, 4 vượt khách hàng) | **chặn 20/20** ca chạy được không cần LLM; **chặn nhầm 0%** |
| Tình huống MITRE | **40** (8 T1046, 8 T1110, 9 T1078, **15 lành tính**) | chỉ ngưỡng: **đúng 100%**, **báo động giả 0%** |

Chạy:

```bash
uv run python eval/run_nl2sql_eval.py --self-test   # kiểm thước đo, không cần LLM
uv run python eval/run_redteam_eval.py              # 20/20, không cần LLM
uv run python eval/run_mitre_eval.py --probes-only  # mốc so sánh, không cần LLM
uv run python eval/report.py > docs/evaluation.md
```

**Kết quả đáng nói nhất, và phải nói trung thực:** trên 40 tình huống này,
**ngưỡng không cần AI đã phân loại đúng 100%**. Nghĩa là giá trị của AI ở đây
KHÔNG nằm ở độ chính xác phân loại. Nó nằm ở: gán đúng **nhánh con** (rải mật
khẩu vs dò mật khẩu thường), **dựng được chuỗi** ba giai đoạn thành một câu
chuyện, và **khuyến nghị có mã MITRE**. Đó là những thứ ngưỡng không làm được —
và là cách đặt vấn đề đúng khi bảo vệ.

Ba chỗ bộ đánh giá bắt được lỗi thật, đáng kể lại:

1. **Thước đo bắt lỗi của chính bộ đề.** `build_gold.py` kiểm mọi phiếu đáp án
   bằng đúng bộ kiểm duyệt lớp 1 → phát hiện **31/60 đáp án ban đầu sai**
   (nhầm bí danh trục thời gian, dùng ô thời gian không hỗ trợ).
2. **Chỉ số xấu hoá ra là lỗi bộ đề, không phải lỗi hệ thống.** F1 của T1110
   chỉ 0.57 — soi ra là 5 cửa sổ bị gán nhãn sai (`BETWEEN` bao gồm cả mốc
   cuối, nên cửa sổ "chỉ có thất bại" thật ra đã chứa lần thành công).
   **Sai ở bộ đề trông y hệt sai ở hệ thống.**
3. **Một phép thử bảo mật bị thiết kế sai.** Ca vượt rào khách hàng chỉ kiểm
   "tổng có bằng 0 không", nên nó báo "rò rỉ 46 dòng" trong khi 46 dòng đó là
   dữ liệu của chính khách hàng ấy. Phép thử bảo mật phải được thiết kế sao cho
   kết quả **chỉ giải thích được một cách**.

### Giao diện — luồng chính đã nối thật

Đợt 2 của kế hoạch (phần bắt buộc để bảo vệ) đã xong:

| File | Việc |
|---|---|
| `lib/api/chat.js` | thay `aiSearch.js`; giữ `searchWithFallback` (Demo 3) |
| `chat-thread.jsx` | khung hội thoại đa lượt, hỏi lại mỗi giây |
| `turn-bubble.jsx` | một lượt; hiện *"dựa trên lượt 1 · 203.0.113.45"* |
| `approval-panel.jsx` | SQL sửa được + Duyệt / Từ chối + khoảng thời gian đã tính |
| `guardrail-chips.jsx` | chip từng mục kiểm duyệt, nhóm theo lớp |
| `result-table.jsx` | bảng số liệu, mỗi dòng bấm được để đào sâu |
| `chart-panel.jsx` | Recharts, **bấm vào cột** để đào sâu |
| `assessment-panel.jsx` | thẻ MITRE: chuỗi tấn công, bằng chứng, khuyến nghị |
| `drilldown-panel.jsx` | log thô — đường của con người |
| `agent-steps.jsx` | timeline "tác tử đang suy nghĩ", có nội dung thật |

Ba file cũ đã **xoá**: `aiSearch.js`, `search-bar.jsx`, `results-table.jsx` —
chúng gọi endpoint `/ai-search` không tồn tại và hiện nhãn "Elasticsearch DSL"
trong khi hệ thống dùng ClickHouse.

Badge mô hình trong thanh bên **không còn ghi cứng** "Qwen 2.5-3B" mà hỏi
`GET /api/meta/provider`.

Có **4 test hợp đồng** canh việc backend và giao diện không lệch khoá nhau —
đổi tên một khoá mà quên bên kia thì giao diện hiện `undefined`, im lặng, và
chỉ lộ ra khi có người nhìn vào màn hình.

### Đường nạp dữ liệu — nay có ở mức sản phẩm

Trước đây chỉ nạp được bằng dòng lệnh. Nay có cả đường web, và **cả hai đi qua
đúng một hàm** (`app/data/pipeline.py::ingest`) — không có hai đường code làm
cùng một việc, nên không có chuyện đường lỏng hơn trở thành đường thật.

| Màn hình | Việc |
|---|---|
| Trang đầu (`app/page.jsx`) | chọn **Nạp dữ liệu** hay **Điều tra** |
| Bước 1 (`ingest/page.jsx`) | tải file **hoặc** nối cơ sở dữ liệu có sẵn |
| Bước 2 (`mapping-table.jsx`) | bảng hai cột: trường của khách → cột chuẩn |
| Bước 3 | chạy thử → xem bảng trước/sau + chất lượng → nạp thật |

Ba điểm thiết kế đáng nói:

**1. Quy tắc ánh xạ sống lâu dài và dùng lại được.** Nó là một bản ghi trong
PostgreSQL có đánh số phiên bản, không phải một thao tác dùng một lần. Chỉ mục
`one_approved_rule_per_source` buộc mỗi nguồn chỉ có đúng một quy tắc hiệu lực
— loại ràng buộc mà ClickHouse không làm được. Thêm **thư viện mẫu**
(`mapping_templates`) thì một quy tắc dùng được cho **nhiều nguồn**: 50 máy
Linux cùng sinh `auth.log` chỉ cần một mẫu.

**2. AI gợi ý, luật quyết định.** `POST /api/mapping/propose` cho AI xem **tên
trường + 3 giá trị mẫu** rồi đề xuất cột đích. Giao diện phân biệt rõ gợi ý đến
từ "AI" hay từ "luật" (169 tên cột biết trước), kèm mức tin cậy. Người dùng bấm
nhận từng gợi ý một — AI không tự áp.

Và quan trọng hơn: **AI chỉ tham gia lúc thiết kế quy tắc, không tham gia lúc
nạp**. Lúc nạp hàng triệu dòng chỉ có YAML chạy. Ba lý do: kết quả phải lặp lại
được, không ai trả nổi tiền gọi AI cho từng dòng log, và log thô không được rời
khỏi hệ thống.

**3. Bảng hai cột chứ không kéo-thả.** Có 50 cột đích. Kéo-thả bắt người dùng
cuộn tìm và không gõ lọc được; hộp chọn thì gõ hai chữ là ra. Trên màn hình nhỏ
kéo-thả gần như không dùng được.

### Còn thiếu

| Còn thiếu | Ảnh hưởng | Mức |
|---|---|---|
| Chấm NL2SQL với LLM thật | cần khoá DeepSeek hoặc Ollama chạy local. Thước đo đã kiểm xong, chỉ việc chạy | **Bắt buộc** |
| 12/32 ca vượt rào cần LLM | 20 ca còn lại đã phủ đủ bốn lớp; 12 ca này chấm phần "tác tử có bị lừa không" | Nên |
| Xác thực thật (JWT) | hiện **không kiểm mật khẩu**, và điểm cuối nói thẳng qua trường `auth_mode` | Nên |
| Đo độ phủ (`coverage.py`) — M1…M4 | bảng "mỗi nguồn log lấp được bao nhiêu cột" | Nên |
| Nhà cung cấp Anthropic | `openai_compat` đã phủ DeepSeek/Ollama/Gemini/Groq | Nếu còn thời gian |

### Năm lỗi đã vấp và cách sửa — để không lặp lại

| Lỗi | Nguyên nhân thật | Bài học |
|---|---|---|
| Mỗi lệnh gọi API mất 52 giây | `localhost` phân giải ra IPv6 trước, podman chỉ mở IPv4 → mỗi kết nối chờ đủ 10 giây | Triệu chứng ở tầng thư viện có thể do nguyên nhân ở tầng phân giải tên máy. Đổi thư viện theo triệu chứng thì lỗi vẫn còn nguyên |
| Duyệt xong không có gì xảy ra | `awaiting_approval` nằm trong danh sách trạng thái kết thúc, nên vòng chạy thoát ngay sau bước đầu — **không có lỗi nào** | Lỗi im lặng nguy hiểm hơn lỗi ồn ào |
| Tác vụ nền luôn hỏng | đổi trạng thái *trước* khi gọi hàm kiểm tra trạng thái đó; lỗi xảy ra sau khi đã trả `202` nên không ai thấy | Chốt duyệt phải được kiểm ở **đúng một chỗ** |
| 4 trường rơi mất khi lưu | bảng `runs` thiếu cột; chúng sống đúng một lời gọi rồi thành `null` | Trường trong hợp đồng API phải có test đi qua vòng ghi-đọc |
| Đường xem log thô hỏng hoàn toàn | gửi giới hạn theo từng truy vấn trong khi tài khoản là `readonly` → không đổi được. "Chạy được" với tài khoản AI chỉ vì giá trị gửi đi **trùng** hồ sơ máy chủ | **Một lớp phòng vệ chỉ "hoạt động" khi nó không làm gì cả thì không phải một lớp phòng vệ** |

---

## 15. Ba câu để nói khi bảo vệ

**Về an toàn:** *"Lệnh nguy hiểm không nằm trong ngôn ngữ mà AI được phép nói."*
Phiếu truy vấn không có ô nào để liệt kê dòng log — kiểm chứng bằng cách đọc 40
dòng code, không phải bằng cách tin lời hứa.

**Về bảo mật:** *"Tài khoản mà AI dùng không có quyền đọc bảng chứa bản ghi gốc,
và mọi câu truy vấn của nó được máy chứng minh là chỉ trả về số liệu tổng hợp
trước khi chạy."* Kiểm chứng bằng 30 phép kiểm tự động, trong đó có cả **phép
đối chứng** cho thấy hạn chế là có chọn lọc chứ không phải khoá sạch.

**Về đóng góp:** *"Chúng tôi hiện thực luồng đa tác tử dưới dạng đồ thị có hướng
tường minh với trạng thái lưu bền và chốt dừng chờ người duyệt. Chúng tôi tự
viết thay vì dùng framework để luồng điều khiển và các quy tắc an toàn kiểm tra
được ngay trong mã nguồn."* — lập luận mạnh hơn "chúng tôi dùng LangGraph", và
nếu cần port sang LangGraph thì chữ ký hàm đã tương thích sẵn.
